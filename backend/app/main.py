from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

# Chemin ABSOLU vers backend/.env, calculé depuis l'emplacement de ce
# fichier — jamais relatif au répertoire de travail courant. Bug corrigé :
# `load_dotenv()` sans argument ne trouve `.env` que si `uvicorn` est lancé
# depuis le dossier `backend/` lui-même ; lancé depuis la racine du dépôt
# (ou tout autre dossier), le fichier n'était pas trouvé et TOUTES les
# variables d'environnement (ADMIN_ROOT, ADMIN_TOKEN, clés LLM...)
# retombaient silencieusement sur leurs valeurs par défaut. Même principe
# que pour BASE_DIR dans db.py (voir CAHIER_DES_CHARGES, section 3).
_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=_ENV_FILE)

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .core import messages, seo, store
from .core.catalogue import seed_database_if_empty
from .core.config import EXAMPLE_ADMIN_TOKEN, MIN_FILE_URL_SECRET_BYTES, is_prod
from .core.logging_config import get_logger, setup_logging
from sqlalchemy.orm import Session
from .db import Base, SessionLocal, engine, get_db
from .routers import (
    admin_assistant,
    admin_gabarits,
    admin_generation,
    admin_epreuves,
    admin_import,
    admin_misc,
    admin_notifications,
    admin_plans,
    admin_referentiel,
    admin_sauvegardes,
    assistant,
    auth,
    avatars,
    entrainement,
    epreuves,
    files,
    me,
    notifications,
    subscriptions,
    ws,
)

setup_logging()
log = get_logger("main")

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"
if not _ENV_FILE.exists() and not is_prod():
    log.warning(
        "Aucun fichier .env trouvé à %s — copie backend/.env.example vers backend/.env "
        "si tu veux configurer ADMIN_ROOT, les clés LLM, etc.",
        _ENV_FILE,
    )

MAX_CONVERSATIONS_PAR_EPREUVE = store.MAX_CONVERSATIONS_PAR_EPREUVE
MAX_HISTORIQUE = store.MAX_HISTORIQUE


def _ensure_users_role_column() -> None:
    """Migration minimale et idempotente : ajoute la colonne `users.role`
    aux bases créées avant l'introduction des rôles. `create_all` ne crée
    QUE les tables absentes et ne modifie jamais une table existante. La
    syntaxe `ALTER TABLE ... ADD COLUMN ... DEFAULT` est acceptée à la
    fois par SQLite et PostgreSQL."""
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy import text as sa_text

    try:
        colonnes = {c["name"] for c in sa_inspect(engine).get_columns("users")}
    except Exception:
        # Table vide ou absente (premier démarrage) : rien à migrer.
        return
    if "role" not in colonnes:
        with engine.begin() as conn:
            conn.execute(sa_text("ALTER TABLE users ADD COLUMN role VARCHAR(16) NOT NULL DEFAULT 'user'"))


def _ensure_users_avatar_version() -> None:
    """Migration minimale et idempotente : ajoute `users.avatar_version` (photo de profil ; 0 = aucune) aux bases
    créées avant l'avatar. Même syntaxe `ADD COLUMN … NOT NULL DEFAULT` sur SQLite et PostgreSQL."""
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy import text as sa_text

    try:
        colonnes = {c["name"] for c in sa_inspect(engine).get_columns("users")}
    except Exception:
        return
    if "avatar_version" not in colonnes:
        with engine.begin() as conn:
            conn.execute(sa_text("ALTER TABLE users ADD COLUMN avatar_version INTEGER NOT NULL DEFAULT 0"))


def _ensure_epreuve_files_sujet_index() -> None:
    """Migration minimale et idempotente pour le multi-sujets : ajoute la
    colonne `epreuve_files.sujet_index` (INTEGER NOT NULL DEFAULT 0). Les
    bases existantes (créées avant le multi-sujets) posent cette colonne à 0 —
    chaque document hérite ainsi de l'index du sujet principal, aucun
    renommage de fichier n'est nécessaire (la clé de l'index 0 conserve le
    nom historique `sujet.md`/`corrige.md`)."""
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy import text as sa_text

    try:
        colonnes = {c["name"] for c in sa_inspect(engine).get_columns("epreuve_files")}
    except Exception:
        return
    if "sujet_index" not in colonnes:
        with engine.begin() as conn:
            conn.execute(sa_text("ALTER TABLE epreuve_files ADD COLUMN sujet_index INTEGER NOT NULL DEFAULT 0"))


def _ensure_epreuve_files_document_unique() -> None:
    """Migration minimale et idempotente : crée l'index unique partiel
    `uq_epreuve_files_document` sur les documents Markdown.

    `create_all` ne crée QUE les tables absentes : un index déclaré dans le
    modèle n'est donc jamais ajouté à une base existante. Il faut le créer
    explicitement, une seule fois.

    Si des doublons préexistent, la création échouerait et rendrait le
    service incapable de démarrer. On les signale alors en ERROR et on
    laisse l'index absent (l'application continue : c'est la micro-migration
    `sujet_index` qui a pu créer ces doublons, et un opérateur doit trancher
    avant de purger) — un index unique qui casse le déploiement serait
    pire que le risque qu'il couvre.
    """
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy import text as sa_text

    try:
        noms = {ix["name"] for ix in sa_inspect(engine).get_indexes("epreuve_files")}
    except Exception:
        return
    if "uq_epreuve_files_document" in noms:
        return

    with engine.begin() as conn:
        doublons = conn.execute(
            sa_text(
                "SELECT epreuve_id, cible, sujet_index, COUNT(*) AS n "
                "FROM epreuve_files WHERE format = 'md' "
                # `HAVING COUNT(*) > 1` et NON `HAVING n > 1` : PostgreSQL
                # refuse un alias de colonne dans HAVING (UndefinedColumn),
                # SQLite l'accepte. La production étant sur PostgreSQL, seul
                # COUNT(*) fonctionne sur les deux moteurs.
                "GROUP BY epreuve_id, cible, sujet_index HAVING COUNT(*) > 1"
            )
        ).fetchall()
    if doublons:
        log.error(
            "epreuve_files : %s groupe(s) de documents Markdown en double "
            "(epreuve_id, cible, sujet_index) — index unique NON créé, "
            "purger les doublons puis redémarrer. Détail : %s",
            len(doublons),
            doublons[:10],
        )
        return

    with engine.begin() as conn:
        # `IF NOT EXISTS` : sûr même si un autre worker a créé l'index
        # entretemps (plusieurs instances redémarrant en même temps).
        conn.execute(
            sa_text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_epreuve_files_document "
                "ON epreuve_files (epreuve_id, cible, sujet_index) "
                "WHERE format = 'md'"
            )
        )


def _check_prod_config() -> None:
    """Refuse de démarrer en production si une variable de sécurité est
    absente ou faible.

    ``is_prod()`` gouverne cinq décisions (cookie ``Secure``, refus du
    mock-login, refus du jeton d'exemple, ``ADMIN_ROOT`` obligatoire, webhook
    de paiement). Toutes basculent en mode dégradé si la variable
    correspondante manque. Mieux vaut un échec de démarrage visible qu'un
    service qui accepte une connexion par simple email.
    """
    problems: list[str] = []

    admin_token = os.getenv("ADMIN_TOKEN", "").strip()
    if not admin_token:
        problems.append("ADMIN_TOKEN absent")
    elif admin_token == EXAMPLE_ADMIN_TOKEN:
        problems.append("ADMIN_TOKEN encore égal à la valeur d'exemple")

    if not os.getenv("ADMIN_ROOT", "").strip():
        problems.append("ADMIN_ROOT absent (personne ne pourrait se connecter)")

    if os.getenv("AUTH_MODE", "").strip().lower() != "google":
        problems.append("AUTH_MODE doit valoir 'google' (le mock-login est refusé hors démo)")

    if not os.getenv("GOOGLE_CLIENT_ID", "").strip():
        problems.append("GOOGLE_CLIENT_ID absent")

    secret = os.getenv("FILE_URL_SECRET", "")
    if len(secret.encode("utf-8")) < MIN_FILE_URL_SECRET_BYTES:
        problems.append(
            f"FILE_URL_SECRET trop court ({len(secret.encode('utf-8'))} octets, "
            f"minimum {MIN_FILE_URL_SECRET_BYTES})"
        )

    if problems:
        raise RuntimeError(
            "Configuration de production incomplète — démarrage refusé :\n  - "
            + "\n  - ".join(problems)
        )


@asynccontextmanager
def _ensure_indexes() -> None:
    """Index composites des requêtes chaudes (accès, catalogue). `CREATE INDEX
    IF NOT EXISTS` est accepté par SQLite et PostgreSQL ; `create_all` ne
    pose pas d'index sur les tables déjà existantes."""
    from sqlalchemy import text as sa_text

    with engine.begin() as conn:
        for ddl in (
            "CREATE INDEX IF NOT EXISTS ix_subscriptions_user_statut_end ON subscriptions (user_id, statut, end_date)",
            "CREATE INDEX IF NOT EXISTS ix_epreuves_catalogue ON epreuves (statut, classe, matiere, annee)",
        ):
            try:
                conn.execute(sa_text(ddl))
            except Exception:
                log.exception("Index non créé : %s", ddl)


def _ensure_subscriptions_plan_id() -> None:
    """Migration minimale et idempotente : ajoute `subscriptions.plan_id`
    (formule achetée) aux bases créées avant les formules."""
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy import text as sa_text

    try:
        colonnes = {c["name"] for c in sa_inspect(engine).get_columns("subscriptions")}
    except Exception:
        return
    if "plan_id" not in colonnes:
        with engine.begin() as conn:
            conn.execute(sa_text("ALTER TABLE subscriptions ADD COLUMN plan_id VARCHAR"))


async def lifespan(app: FastAPI):
    """Vérifie la configuration, crée les tables au démarrage, applique les
    micro-migrations des colonnes `users.role` et `epreuve_files.sujet_index`,
    et importe le contenu de seed si la table `epreuves` est vide. Le seed
    n'est PAS bloquant : un échec de stockage (bucket manquant, réseau…) est
    journalisé et le serveur démarre quand même — l'import reste possible
    ensuite via l'admin."""
    if is_prod():
        _check_prod_config()
    Base.metadata.create_all(bind=engine)
    _ensure_users_role_column()
    _ensure_users_avatar_version()
    _ensure_epreuve_files_sujet_index()
    _ensure_epreuve_files_document_unique()
    _ensure_subscriptions_plan_id()
    _ensure_indexes()
    db = SessionLocal()
    try:
        from .core.referentiel_options import seed_referentiel_options

        seed_referentiel_options(db)
    except Exception:
        log.exception("Seed referentiel_options impossible au démarrage")
    try:
        from .core.plans import seed_plans

        seed_plans(db)
    except Exception:
        log.exception("Seed des formules impossible au démarrage")
    try:
        seed_database_if_empty(db)
    except Exception:
        log.exception(
            "Seed du catalogue impossible au démarrage — le serveur démarre "
            "sans contenu (vérifier le backend de stockage / le bucket)."
        )
    finally:
        db.close()
    log.info(
        "Démarrage backend — DATABASE_URL=%s",
        engine.url.render_as_string(hide_password=True),
    )
    yield
    log.info("Arrêt backend")


# Documentation OpenAPI : publique en développement, en production servie à
# un chemin secret (DOCS_PATH) ou totalement fermée si DOCS_PATH absent —
# Voir DEPLOIEMENT.md/Render. Swagger UI (rechargé par le navigateur) suit
# automatiquement openapi_url sous le même chemin secret.
docs_path = os.getenv("DOCS_PATH", "").strip().strip("/")
if is_prod() and not docs_path:
    docs_url = redoc_url = openapi_url = None
else:
    docs_url = f"/{docs_path}" if docs_path else "/docs"
    redoc_url = f"/{docs_path}/redoc" if docs_path else "/redoc"
    openapi_url = f"/{docs_path}/openapi.json" if docs_path else "/openapi.json"

log.info(
    "Documentation OpenAPI active: %s",
    docs_url or "désactivée en production (DOCS_PATH non défini)",
)

app = FastAPI(
    title="Copies & Corrigés API",
    lifespan=lifespan,
    docs_url=docs_url,
    redoc_url=redoc_url,
    openapi_url=openapi_url,
)

app.add_middleware(GZipMiddleware, minimum_size=1024)

# Headers de sécurité de base sur toutes les réponses (dont le frontend
# servi en service unifié). Pas de CSP complète pour l'instant : Google
# Identity Services injecte un iframe + scripts inline et KaTeX pose des
# styles inline — une politique trop stricte casserait la connexion
# Google et le rendu des formules ; à introduire en report-only d'abord.
def _build_csp() -> str:
    """Politique de contenu : tout depuis l'origine, plus Google Identity
    (connexion) et l'hôte du stockage objet (les images sont servies par
    redirection vers une URL signée du bucket). `style-src 'unsafe-inline'` :
    KaTeX et React posent des styles inline."""
    from urllib.parse import urlparse

    storage = urlparse(os.getenv("STORAGE_ENDPOINT_URL", "")).netloc
    img = "'self' data: blob:" + (f" https://{storage} https://*.{storage}" if storage else "")
    return "; ".join(
        [
            "default-src 'self'",
            "script-src 'self' https://accounts.google.com",
            "style-src 'self' 'unsafe-inline' https://accounts.google.com",
            f"img-src {img}",
            "font-src 'self' data:",
            "connect-src 'self' https://accounts.google.com",
            "frame-src https://accounts.google.com",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
            "report-uri /api/csp-report",
        ]
    )


_CSP = _build_csp()


@app.post("/api/csp-report", include_in_schema=False)
async def csp_report(request: Request):
    """Reçoit les violations CSP (journalisées, tronquées, sans réponse)."""
    body = (await request.body())[:1000].decode("utf-8", errors="replace")
    log.warning("Violation CSP : %s", body)
    return Response(status_code=204)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if is_prod():
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    # CSP : en mode « report-only » tant que CSP_ENFORCE n'est pas "true"
    # (violations journalisées par /api/csp-report, rien n'est bloqué).
    nom = "Content-Security-Policy" if os.getenv("CSP_ENFORCE", "").strip().lower() == "true" else "Content-Security-Policy-Report-Only"
    response.headers.setdefault(nom, _CSP)
    return response

# Origines autorisées : configurable via CORS_ORIGINS (liste séparée par des
# virgules). Défaut : le serveur de dev Vite (frontend et backend ont des
# origines distinctes en local, d'où allow_credentials=True pour le dev).
# En production, le déploiement est un service UNIFIÉ (backend sert le
# frontend build sur la même origine) : CORS n'intervient pas — l'origine
# exacte du domaine est déclarée via CORS_ORIGINS si besoin. Plus de regex
# `https://*.onrender.com` ici : tous les sous-domaines onrender.com
# partagent le même site (SameSite=Lax ne bloque donc rien), ainsi
# autoriser n'importe quelle app gratuite onrender.com en origine
# permettrait à un site tiers d'envoyer des requêtes credentialées
# (lecture du profil/des notes, URLs signées des corrigés) sans jamais
# être bloqué par le navigateur.
_cors_origins = [
    o.strip() for o in (os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")) if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Admin-Session"],
)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Même réponse que le gestionnaire par défaut de FastAPI, avec le message traduit quand le client
    demande l'anglais (`Accept-Language: en`)."""
    detail = exc.detail
    if isinstance(detail, str):
        detail = messages.traduire(detail, request.headers.get("accept-language"))
    return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Journalise les erreurs de validation (422) — essentiel pour
    diagnostiquer une désynchronisation frontend/backend sur la forme d'une
    requête (voir CAHIER_DES_CHARGES, section 12.1 et 12.8).

    Le corps brut n'est plus loggé en WARNING : il peut contenir des
    données sensibles (ex. un id_token Google sur un google-login mal
    formé) — il passe en DEBUG et tronqué à 500 caractères."""
    try:
        body = await request.body()
        body_text = body.decode("utf-8", errors="replace")[:500]
    except Exception:
        body_text = "<illisible>"
    log.warning(
        "Erreur de validation (422) sur %s %s — erreurs=%s",
        request.method,
        request.url.path,
        str(exc.errors())[:4000],  # les erreurs embarquent l'entrée complète : bornée pour le journal
    )
    log.debug("Corps brut (tronqué) reçu : %s", body_text)
    # jsonable_encoder : les erreurs pydantic contiennent parfois des objets
    # non sérialisables (ex. ValueError dans ctx des @field_validator).
    from fastapi.encoders import jsonable_encoder

    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(exc.errors())})


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Filet de sécurité : aucune exception non gérée ne doit rester
    silencieuse — journalise la trace complète avant de renvoyer une 500
    générique (jamais de détail d'implémentation exposé au client)."""
    log.exception("Exception non gérée sur %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(status_code=500, content={"detail": "Erreur interne du serveur"})


# Envoi de photo : FastAPI lit TOUT le corps multipart avant d'exécuter la route (et avant l'authentification). On refuse donc
# sur `Content-Length` avant toute lecture : fichier de 2 Mo + enveloppe multipart. (Un corps sans Content-Length — transfert
# fragmenté — n'est pas plafonné ici ; la route, elle, ne décode jamais plus de 2 Mo + 1 octet.)
_MAX_CORPS_AVATAR = 2 * 1024 * 1024 + 64 * 1024


@app.middleware("http")
async def plafonner_corps_avatar(request: Request, call_next):
    if request.method == "POST" and request.url.path == "/api/me/avatar":
        longueur = request.headers.get("content-length", "")
        if longueur.isdigit() and int(longueur) > _MAX_CORPS_AVATAR:
            detail = messages.traduire("Photo trop volumineuse (2 Mo maximum)", request.headers.get("accept-language"))
            return JSONResponse({"detail": detail}, status_code=413)
    return await call_next(request)


app.include_router(auth.router)
app.include_router(epreuves.router)
app.include_router(files.router)
app.include_router(avatars.router)
app.include_router(subscriptions.router)
app.include_router(admin_misc.router)
app.include_router(admin_epreuves.router)
app.include_router(admin_import.router)
app.include_router(admin_sauvegardes.router)
app.include_router(admin_referentiel.router)
app.include_router(admin_plans.router)
app.include_router(admin_notifications.router)
app.include_router(admin_assistant.router)
app.include_router(admin_generation.router)
app.include_router(admin_gabarits.router)
app.include_router(entrainement.router)
app.include_router(assistant.router)
app.include_router(me.router)
app.include_router(notifications.router)
app.include_router(ws.router)


@app.get("/api/health/deep")
def health_deep() -> dict:
    """Sonde qui touche la base (`SELECT 1`). À brancher sur un moniteur
    gratuit (toutes les 5 min) : réveille Render ET évite la mise en pause
    d'une base gratuite inactive. Ne révèle rien de la configuration."""
    from sqlalchemy import text as sa_text

    try:
        with engine.connect() as conn:
            conn.execute(sa_text("SELECT 1"))
    except Exception:
        return JSONResponse(status_code=503, content={"status": "db_unavailable"})
    return {"status": "ok"}


@app.get("/api/health")
def health() -> dict:
    """Sonde de santé simple — utilisée pour vérifier que le backend a
    démarré. (N'expose plus `env_file_found`, détail de configuration
    inutile en public.)"""
    return {"status": "ok"}


@app.get("/api/config")
def config() -> dict:
    """Constantes publiques exposées au frontend (plafonds applicatifs)."""
    return {
        "max_conversations_par_epreuve": MAX_CONVERSATIONS_PAR_EPREUVE,
        "max_historique": MAX_HISTORIQUE,
    }


if FRONTEND_DIST.exists():
    class _ImmutableAssets(StaticFiles):
        """Les fichiers de /assets portent un hash dans leur nom : un an de
        cache navigateur, jamais revalidé."""

        async def get_response(self, path, scope):
            response = await super().get_response(path, scope)
            if response.status_code == 200:
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return response

    app.mount("/assets", _ImmutableAssets(directory=str(FRONTEND_DIST / "assets")), name="assets")

    _FRONTEND_DIST_RESOLVED = FRONTEND_DIST.resolve()

    _INDEX_TEMPLATE = (FRONTEND_DIST / "index.html").read_text(encoding="utf-8")

    @app.get("/robots.txt", include_in_schema=False)
    def robots(request: Request):
        return Response(seo.robots_txt(request), media_type="text/plain")

    @app.get("/sitemap.xml", include_in_schema=False)
    def sitemap(request: Request, db: Session = Depends(get_db)):
        return Response(seo.sitemap_xml(db, request), media_type="application/xml")

    @app.get("/{full_path:path}")
    async def spa_catch_all(full_path: str, request: Request):
        """Sert `frontend/dist` (service unifié, voir DEPLOIEMENT.md) :
        toute route qui n'est ni une API ni un fichier statique existant
        renvoie `index.html`, laissant React Router gérer la navigation
        côté client plutôt que de renvoyer une 404.

        Sécurité : le chemin est résolu puis CONFINÉ à frontend/dist (même
        garde que LocalStorage._path) — sans ce contrôle, une requête
        brute `/../backend/.env` (curl ne normalise pas les segments
        contrairement aux navigateurs) sortait du dossier et servait un
        fichier arbitraire, .env compris. Les chemins /api/* inconnus
        répondent 404 JSON (contrat d'API) plutôt qu'index.html."""
        if full_path.startswith("api/") or full_path == "api":
            return JSONResponse(status_code=404, content={"detail": "Ressource API introuvable"})
        if full_path:
            candidate = (FRONTEND_DIST / full_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(_FRONTEND_DIST_RESOLVED):
                return FileResponse(candidate)
        # index.html référence les assets hachés du déploiement courant : il
        # doit toujours être revalidé. Titre/description injectés pour les
        # pages d'épreuve (aperçus de partage), image de partage absolue.
        epreuve = None
        if full_path.startswith("epreuve/") and full_path.count("/") == 1:
            with SessionLocal() as db:
                epreuve = seo.published_epreuve(db, full_path.split("/", 1)[1])
                page = seo.render_index(_INDEX_TEMPLATE, request, epreuve)
        else:
            page = seo.render_index(_INDEX_TEMPLATE, request)
        return HTMLResponse(page, headers={"Cache-Control": "no-cache"})

    log.info("Service unifié activé: frontend/dist servi par le backend")
else:
    log.info("frontend/dist absent — l'API tourne seule (mode développement)")
