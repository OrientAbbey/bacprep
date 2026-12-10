from __future__ import annotations

import logging

import mimetypes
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
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from sqlalchemy.orm import Session

from .domains.catalogue import seo
from .core import store
from .core.catalogue import seed_database_if_empty
from .core.config import EXAMPLE_ADMIN_TOKEN, MIN_FILE_URL_SECRET_BYTES, is_prod
from .core.errors import installer_handlers as installer_handlers_erreurs
from .core.logging_config import log_json_actif, get_logger, setup_logging
from .db import IS_SQLITE, Base, SessionLocal, engine, get_db
from .domains.abonnements import api as subscriptions, api_admin as admin_plans
from .domains.assistant import api as assistant, api_admin as admin_assistant
from .domains.banque import api as banque, api_admin as admin_banque
from .domains.catalogue import api as epreuves
from .domains.communication import (
    api_calendrier as calendrier,
    api_admin_misc as admin_misc,
    api_admin_notifications as admin_notifications,
    api_notifications as notifications,
)
from .domains.comptes import api as me, api_auth as auth, api_avatar as avatar
from .domains.entrainement import api as entrainement, api_admin as admin_gabarits
from .domains.epreuves_admin import (
    api_epreuves as admin_epreuves,
    api_generation as admin_generation,
)
from .domains.sauvegardes import api as admin_sauvegardes, api_import as admin_import
from .routers import (
    cron,
    essais,
    admin_referentiel,
    files,
    ws,
)

setup_logging()
log = get_logger("main")

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"

# Sur Windows, la base MIME de Python ne connaît pas toujours les formats de
# polices modernes : StaticFiles servirait alors les .woff2 en
# `application/octet-stream`. Les déclarer ici garantit que Chromium (et
# tout navigateur) les traite comme des polices dans tous les environnements.
for _extension, _mime in {
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
}.items():
    mimetypes.add_type(_mime, _extension)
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


def _ensure_epreuve_files_sujet_index() -> None:
    """Migration minimale et idempotente pour le multi-sujets : ajoute la
    colonne `epreuve_files.sujet_index` (INTEGER NOT NULL DEFAULT 0). Les
    bases existantes (créées avant ce chantier) posent cette colonne à 0 —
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


def _migrer_schema() -> None:
    """Amène une base existante au schéma attendu par le code déployé.

    Ces réparations étaient auparavant réservées à
    `scripts_dev/migrate_2026_11.py`, qu'un déploiement Render n'exécute pas :
    une base en retard faisait échouer l'ORM à la première requête
    (`UndefinedColumn: plans.prix_ak` → `500` sur `/api/pricing`, et lecture
    impossible de `users.matricule` / `users.solde_ak` à la connexion).

    Un échec ici ne doit pas empêcher le démarrage (le service resterait alors
    totalement indisponible) : on journalise l'erreur en ERROR — elle est
    visible dans les logs Render — et la route concernée continuera de
    répondre `500` jusqu'à la correction. Le rétrofill des matricules et des
    prix AK est lui aussi non bloquant.
    """
    from .core.schema_migrations import (
        assurer_index,
        reparer_schema,
        retrofill_matricules,
        retrofill_prix_ak,
    )

    try:
        applique = reparer_schema(engine)
        if applique["renommees"] or applique["ajoutees"]:
            log.info(
                "Schéma réparé — renommages : %s ; colonnes ajoutées : %s",
                applique["renommees"] or "aucun",
                applique["ajoutees"] or "aucune",
            )
    except Exception:
        log.exception(
            "Réparation du schéma impossible — les routes lisant les colonnes "
            "manquantes répondront 500 jusqu'à correction"
        )
        return

    try:
        crees = assurer_index(engine)
        if crees:
            log.info("Index créés : %s", crees)
    except Exception:
        log.exception("Création des index impossible (sans impact sur les routes)")

    db = SessionLocal()
    try:
        matricules = retrofill_matricules(db)
        if matricules:
            log.info("Rétrofill : %d matricule(s) attribué(s)", matricules)
    except Exception:
        log.exception("Rétrofill des matricules impossible")
    finally:
        db.close()

    db = SessionLocal()
    try:
        prix_ak = retrofill_prix_ak(db)
        if prix_ak:
            log.info("Rétrofill : %d formule(s) dotée(s) d'un prix AK", prix_ak)
    except Exception:
        log.exception("Rétrofill des prix AK impossible")
    finally:
        db.close()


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


def _ensure_job_tracking_columns() -> None:
    """Migration minimale et idempotente des colonnes de suivi des jobs.

    `create_all` ne crée QUE les tables absentes et ne modifie jamais une
    table existante : les bases déjà déployées n'auraient jamais `started_at`,
    `heartbeat_at`, `phase`, `phase_started_at` ni `duration_ms`. Sans cette
    migration, la première lecture d'un job lèverait `UndefinedColumn` sur
    PostgreSQL — c'est-à-dire en production, et seulement là.

    La syntaxe `ALTER TABLE ... ADD COLUMN ...` est acceptée par SQLite et
    PostgreSQL. Le type d'horodatage diffère : SQLite n'a que `TIMESTAMP`,
    tandis que PostgreSQL doit conserver le fuseau (`TIMESTAMP WITH TIME
    ZONE`) pour que `UTCDateTime` relise les valeurs sans décalage.
    """
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy import text as sa_text

    horodatage = "TIMESTAMP" if IS_SQLITE else "TIMESTAMP WITH TIME ZONE"
    ajouts: dict[str, list[tuple[str, str]]] = {
        "sauvegarde_jobs": [
            ("started_at", horodatage),
            ("heartbeat_at", horodatage),
            ("phase", "VARCHAR(40) NOT NULL DEFAULT ''"),
            ("phase_started_at", horodatage),
            ("duration_ms", "INTEGER"),
            ("worker_id", "VARCHAR(64)"),
            ("attempts", "INTEGER NOT NULL DEFAULT 0"),
            ("params_json", "TEXT NOT NULL DEFAULT '{}'"),
        ],
        "import_jobs": [
            ("started_at", horodatage),
            ("heartbeat_at", horodatage),
            ("duration_ms", "INTEGER"),
            ("worker_id", "VARCHAR(64)"),
            ("attempts", "INTEGER NOT NULL DEFAULT 0"),
            ("params_json", "TEXT NOT NULL DEFAULT '{}'"),
        ],
    }
    for table, colonnes in ajouts.items():
        try:
            existantes = {c["name"] for c in sa_inspect(engine).get_columns(table)}
        except Exception:
            # Table absente (premier démarrage) : `create_all` vient de la
            # créer avec toutes les colonnes, rien à migrer.
            continue
        for nom, type_sql in colonnes:
            if nom in existantes:
                continue
            with engine.begin() as conn:
                conn.execute(sa_text(f"ALTER TABLE {table} ADD COLUMN {nom} {type_sql}"))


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
    from .core.textsearch import activer_unaccent

    activer_unaccent()
    _ensure_users_role_column()
    _ensure_epreuve_files_sujet_index()
    _ensure_epreuve_files_document_unique()
    # Après `create_all` (les tables neuves sont complètes) et après les
    # micro-migrations historiques : complète les bases antérieures au
    # chantier « matricule + monnaie AK » (colonnes `plans.prix_ak`,
    # `users.solde_ak`…), sans quoi l'ORM échoue sur ces colonnes.
    _migrer_schema()
    # Ajoute les colonnes de suivi des jobs aux installations antérieures à la
    # file persistée. L'opération est idempotente sur SQLite et PostgreSQL.
    _ensure_job_tracking_columns()
    db = SessionLocal()
    try:
        from .core.referentiel_options import seed_referentiel_options

        seed_referentiel_options(db)
        from .core.plans import seed_plans

        seed_plans(db)
    except Exception:
        log.exception("Seed referentiel_options impossible au démarrage")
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
    # Le worker consomme la file persistée en base. Il démarre APRÈS les
    # migrations et le seed : reprendre un job avant que les colonnes de suivi
    # existent le ferait échouer sur `UndefinedColumn`.
    from .core.job_queue import arreter_worker, demarrer_worker

    worker = demarrer_worker()
    try:
        yield
    finally:
        arreter_worker(worker)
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

# Erreurs applicatives typées (voir core/errors.py) : traduction JSON centralisée.
installer_handlers_erreurs(app)

app.add_middleware(GZipMiddleware, minimum_size=1024)

# Headers de sécurité de base sur toutes les réponses (dont le frontend
# servi en service unifié). Pas de CSP complète pour l'instant : Google
# Identity Services injecte un iframe + scripts inline et KaTeX pose des
# styles inline — une politique trop stricte casserait la connexion
# Google et le rendu des formules ; à introduire en report-only d'abord.
_CSP = (
    "default-src 'self'; script-src 'self' https://accounts.google.com; "
    "style-src 'self' 'unsafe-inline' https://accounts.google.com; "
    "img-src 'self' data: blob: https:; font-src 'self' data:; "
    "connect-src 'self' https://accounts.google.com; frame-src https://accounts.google.com; "
    "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
)


@app.middleware("http")
async def journal_requete(request: Request, call_next):
    """Mode LOG_FORMAT=json : une ligne par requête (méthode, chemin, statut,
    durée, identifiant de requête). Les clés (`method`, `path`, `status_code`,
    `request_id`, `duration_ms`) sont celles filtrées par le log explorer de
    Render. Ni IP, ni requête, ni corps : pas de donnée personnelle dans les
    journaux. L'identifiant revient dans `X-Request-ID` pour relier un
    signalement d'erreur à sa ligne de log."""
    if not log_json_actif():
        return await call_next(request)
    import secrets
    import time

    rid = secrets.token_hex(6)
    debut = time.perf_counter()
    statut = 500
    try:
        response = await call_next(request)
        statut = response.status_code
        response.headers["X-Request-ID"] = rid
        return response
    finally:
        chemin = request.url.path
        if not (chemin.startswith("/assets/") or chemin == "/api/admin/heartbeat"):
            logging.getLogger("bacprep.requete").info(
                "requête",
                extra={"request_id": rid, "method": request.method, "path": chemin, "status_code": statut, "duration_ms": round((time.perf_counter() - debut) * 1000)},
            )


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Middleware qui ajoute les en-têtes de sécurité (nosniff, anti-frame, referrer, HSTS et CSP en rapport seul en production)."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if is_prod():
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        # CSP en mode RAPPORT SEUL (rien n'est bloqué) : les violations
        # apparaissent dans la console du navigateur ; passer à
        # `Content-Security-Policy` une fois la politique validée.
        response.headers.setdefault("Content-Security-Policy-Report-Only", _CSP)
    if request.url.path in ("/sw.js", "/registerSW.js", "/manifest.webmanifest", "/index.html", "/"):
        # Le service worker et le manifeste doivent toujours être revalidés : un
        # sw.js mis en cache trop longtemps retarde les mises à jour de l'application.
        response.headers["Cache-Control"] = "no-cache"
    if request.url.path.startswith("/assets/"):
        # Fichiers Vite au nom haché : le contenu ne change jamais sous un même nom.
        response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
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
        exc.errors(),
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


app.include_router(auth.router)
app.include_router(epreuves.router)
app.include_router(files.router)
app.include_router(subscriptions.router)
app.include_router(admin_misc.router)
app.include_router(admin_epreuves.router)
app.include_router(admin_import.router)
app.include_router(admin_sauvegardes.router)
app.include_router(admin_referentiel.router)
app.include_router(admin_plans.router)
app.include_router(calendrier.public)
app.include_router(calendrier.admin)
app.include_router(essais.router)
app.include_router(entrainement.router)
app.include_router(admin_gabarits.router)
app.include_router(admin_banque.router)
app.include_router(banque.router)
app.include_router(admin_generation.router)
app.include_router(avatar.router)
app.include_router(cron.router)
app.include_router(admin_notifications.router)
app.include_router(admin_assistant.router)
app.include_router(assistant.router)
app.include_router(me.router)
app.include_router(notifications.router)
app.include_router(ws.router)


@app.get("/api/health")
def health() -> dict:
    """Sonde de santé : vérifie aussi la base (`SELECT 1`). Appelée chaque
    jour par GitHub Actions — l'activité maintient le projet Supabase
    gratuit éveillé. (N'expose aucun détail de configuration.)"""
    from sqlalchemy import text

    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/api/health/live")
def health_live() -> dict:
    """Sonde de vivacité SANS base de données (healthCheckPath de Render)."""
    return {"status": "ok"}


@app.get("/api/health/ip")
def health_ip(request: Request) -> dict:
    """Renvoie l'IP que le serveur compte pour le rate-limit : contrôle de
    déploiement (envoyer un faux `True-Client-IP` et vérifier que la valeur
    renvoyée ne change pas — sinon TRUST_CLIENT_IP_HEADERS=0)."""
    from .core.rate_limit import client_ip

    return {"ip": client_ip(request)}


@app.get("/api/config")
def config() -> dict:
    """Constantes publiques exposées au frontend (plafonds applicatifs)."""
    return {
        "max_conversations_par_epreuve": MAX_CONVERSATIONS_PAR_EPREUVE,
        "max_historique": MAX_HISTORIQUE,
    }


# SEO : déclarés HORS du bloc `if FRONTEND_DIST.exists()` (ils ne dépendent
# que de la base et de la requête) pour rester servis même si le build
# frontend est absent — et pour rester testables sans lancer `npm run build`.
# Le résultat change au rythme des publications, pas à chaque seconde : une
# heure de cache navigateur/proxy suffit et évite de reconstruire le plan de
# crawl à chaque passage d'un robot.
_ENTETES_SEO = {"Cache-Control": "public, max-age=3600"}


@app.get("/robots.txt", include_in_schema=False)
def robots_txt(request: Request) -> Response:
    """Route /robots.txt : délègue la génération au module SEO avec les en-têtes de cache adaptés."""
    return Response(seo.robots_txt(request), media_type="text/plain", headers=_ENTETES_SEO)


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml(request: Request, db: Session = Depends(get_db)) -> Response:
    """Route /sitemap.xml : renvoie le sitemap des épreuves publiées au format XML."""
    return Response(seo.sitemap_xml(db, request), media_type="application/xml", headers=_ENTETES_SEO)


if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

    _FRONTEND_DIST_RESOLVED = FRONTEND_DIST.resolve()

    # index.html est lu UNE fois : la page est réécrite en mémoire à chaque
    # requête de navigation (titre/description des épreuves, og:image
    # absolue), relire le fichier à chaque fois serait du disque inutile.
    # Lu APRÈS le build : le service worker précache donc bien le même
    # fichier que celui qui sert de gabarit.
    _INDEX_TEMPLATE = (FRONTEND_DIST / "index.html").read_text(encoding="utf-8")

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
                # HTML servi sur N'IMPORTE QUELLE route client (/admin,
                # /epreuve/x…) : il doit toujours être revalidé. Sinon le
                # navigateur garde un index périmé qui référence des noms de
                # fichiers hachés supprimés au déploiement suivant → 404 sur
                # les chunks (page blanche / erreur de chargement dynamique).
                # Les fichiers /assets/ restent immuables.
                return FileResponse(candidate, headers={"Cache-Control": "no-cache"} if candidate.suffix == ".html" else None)
        # Titre, description et image de partage injectés côté serveur : un
        # aperçu WhatsApp/Facebook n'exécute pas le JavaScript, il ne verrait
        # que le titre générique du gabarit.
        epreuve = None
        if full_path.startswith("epreuve/") and full_path.count("/") == 1:
            epreuve_id = full_path.split("/", 1)[1]
            # Session ouverte à la main (et non `Depends`) : cette route est
            # un attrape-tout, la dépendance serait instanciée pour TOUTES les
            # navigations, y compris celles qui n'interrogent pas la base.
            with SessionLocal() as db:
                epreuve = seo.published_epreuve(db, epreuve_id)
        page = seo.render_index(_INDEX_TEMPLATE, request, epreuve)
        return HTMLResponse(page, headers={"Cache-Control": "no-cache"})

    log.info("Service unifié activé: frontend/dist servi par le backend")
else:
    log.info("frontend/dist absent — l'API tourne seule (mode développement)")
