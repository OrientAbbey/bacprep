from __future__ import annotations

import uuid

from sqlalchemy import (
    Float,
    Boolean,
    Column,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from .db import Base, UTCDateTime, utc_now


def _uid() -> str:
    """Identifiant par défaut (hex UUID4) pour les tables sans slug lisible
    (utilisateurs, souscriptions, paiements, discussions, fichiers...)."""
    return uuid.uuid4().hex


def _short_uid() -> str:
    """Identifiant court d'épreuve (12 hex, ex. ``8f3a2c91ab47``) — utilisé
    dans les storage_key ``epreuves/{niveau}/{annee}/{id}/...``. 12 hex (48
    bits) : une épreuve ne devient pas devinable pour autant (les ids
    restent hors du catalogue public — seuls statut et gratuits s'y voient)."""
    return uuid.uuid4().hex[:12]


class UserORM(Base):
    """Compte élève : email, profil (niveau/classe/établissement),
    consentements RGPD, modération (bannissement) et historique de connexion.

    `role` : "user" (élève) ou "admin" (promu par le root depuis le
    back-office). Le root lui-même n'est PAS représenté par cette colonne —
    il est issu de la variable d'environnement ADMIN_ROOT ; à son login sa
    ligne est alignée sur "admin" pour que la cohérence globale soit lisible."""
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=_uid)
    email = Column(String, unique=True, nullable=False, index=True)
    nom = Column(String, nullable=False, default="")
    role = Column(String(16), nullable=False, default="user", server_default="user")
    # Profil étendu (optionnel, renseigné par l'élève dans sa page Profil) :
    # niveau et classe suivis, établissement.
    niveau = Column(String, nullable=True)
    classe = Column(String, nullable=True)
    etablissement = Column(String, nullable=True)
    # Consentement recueilli À LA CONNEXION (modale granulaire, révocable
    # depuis le profil) : NULL = pas encore demandé ; False = refus explicite
    # (aucune persistance des données concernées) ; True = accepté.
    consent_ia = Column(Boolean, nullable=True)
    consent_notes = Column(Boolean, nullable=True)
    consent_given_at = Column(UTCDateTime, nullable=True)
    # Modération back-office : un compte banni ne peut plus ouvrir (ni
    # conserver) une session ; motif conservé pour le journal admin.
    banni = Column(Boolean, nullable=False, default=False)
    banni_motif = Column(String, nullable=True)
    # Dernière connexion RÉELLE (posée à chaque login, jamais effacée par une
    # déconnexion — contrairement à la table `sessions`, purgée au logout).
    derniere_connexion = Column(UTCDateTime, nullable=True)
    # Identifiant public DICTABLE (ex. « CC-26-A7K3M9 ») : généré serveur à
    # la création, sans aucune donnée personnelle. NULL uniquement pour les
    # comptes créés avant la migration 2026-11 (rétrofillés par
    # `core.schema_migrations`, appliqué au démarrage) ; l'unicité est garantie par l'index.
    matricule = Column(String(16), unique=True, nullable=True, index=True)
    # Monnaie AK (voir core/ak.py) : le solde est DÉNORMALISÉ pour l'affichage
    # rapide, mais la source de vérité comptable est `ak_mouvements`
    # (invariant : solde_ak == SUM(ak_mouvements.montant)).
    solde_ak = Column(Integer, nullable=False, default=0, server_default="0")
    # Série de connexions récompensées : nombre de jours consécutifs et date
    # (ISO « AAAA-MM-JJ », UTC) du dernier gain — sert à l'idempotence par jour.
    ak_serie_jours = Column(Integer, nullable=False, default=0, server_default="0")
    ak_dernier_jour = Column(String(10), nullable=True)
    created_at = Column(UTCDateTime, default=utc_now)


class SessionORM(Base):
    """Session élève active : une seule session par utilisateur, purgée au
    logout, expirée par inactivité (7 j glissants) ou durée maximale (14 j)."""
    __tablename__ = "sessions"

    user_id = Column(String, ForeignKey("users.id"), primary_key=True)
    token = Column(String, unique=True, nullable=False, index=True)
    platform = Column(String, default="web")
    issued_at = Column(UTCDateTime, default=utc_now)
    # Dernier accès constaté (expiration GLISSANTE) — distinct d'issued_at,
    # qui borne la durée de vie MAXIMALE absolue de la session.
    last_seen = Column(UTCDateTime, default=utc_now)


class KickoutNoticeORM(Base):
    """Notification de déconnexion forcée (ancienneté v0, remplacée par
    WebSocket) — filet de secours par sondage."""
    __tablename__ = "kickout_notices"

    user_id = Column(String, ForeignKey("users.id"), primary_key=True)
    message = Column(String, nullable=False)


class AdminLockORM(Base):
    """Verrou de session admin — UNE seule ligne (id='singleton'), qui
    matérialise l'admin actuellement connecté. Persisté en base (et non
    plus dans une simple variable Python en mémoire) pour survivre à un
    redémarrage du backend : un redémarrage ne doit plus libérer
    silencieusement l'accès admin tant que la session n'a pas expiré
    (fenêtre d'inactivité configurée, par défaut 3 min) ou été
    explicitement fermée."""

    __tablename__ = "admin_lock"

    id = Column(String, primary_key=True, default="singleton")
    email = Column(String, nullable=False)
    token = Column(String, nullable=False, index=True)
    since = Column(UTCDateTime, nullable=False)
    last_activity = Column(UTCDateTime, nullable=False)


class EpreuveORM(Base):
    """Une épreuve = des métadonnées de classement en base + des FICHIERS
    (sujet.md, corrige.md, images) dans le stockage objet, référencés par
    `epreuve_files.storage_key`. Le contenu Markdown n'est JAMAIS stocké
    dans la base.

    Classification : niveau (SECONDAIRE/PRIMAIRE) → classe (6e...Terminale,
    code canonique du référentiel) → évaluation (BAC, BEPC, SEQUENCE 1...)
    → matière + année + séries (many-to-many, une épreuve peut couvrir
    plusieurs séries). Toute la classification vit ICI, pas dans
    l'arborescence physique du stockage."""

    __tablename__ = "epreuves"

    id = Column(String, primary_key=True, default=_short_uid)
    niveau = Column(String, nullable=False, default="SECONDAIRE", index=True)
    classe = Column(String, nullable=False, default="terminale", index=True)
    evaluation = Column(String, nullable=False, default="BAC", index=True)
    matiere = Column(String, nullable=False, index=True)
    annee = Column(String, nullable=False, index=True)
    duree = Column(String, nullable=True)
    coefficient = Column(String, nullable=True)
    extrait = Column(String, nullable=False, default="")
    gratuit = Column(Boolean, default=False)
    statut = Column(String, default="brouillon")  # brouillon|a_reviser|publie
    created_at = Column(UTCDateTime, default=utc_now)
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now)

    filieres_rel = relationship(
        "EpreuveFiliereORM",
        backref="epreuve",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    files_rel = relationship(
        "EpreuveFileORM",
        backref="epreuve",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    @property
    def filieres(self) -> list[str]:
        """Liste des séries/filières couvertes (chargées en `selectin`, une
        seule requête groupée pour tout un listing plutôt qu'une par épreuve)."""
        return [f.filiere for f in self.filieres_rel]

    @property
    def images(self) -> list["EpreuveFileORM"]:
        """Images d'illustration (toutes cibles confondues)."""
        return [f for f in self.files_rel if f.format == "image"]

    @property
    def corrige_disponible(self) -> bool:
        """Vrai si un corrigé existe (au moins un sujet en possède un) — la
        présence de la ligne `epreuve_files` du document équivaut à un
        contenu non vide (un enregistrement avec contenu vide est supprimé
        à l'écriture, voir `write_document`)."""
        return any(f.cible == "corrige" and f.format == "md" for f in self.files_rel)

    @property
    def nb_sujets(self) -> int:
        """Nombre de sujets distincts (documents `sujet` Markdown), jamais
        inférieur à 1 — une épreuve possède toujours au moins un sujet."""
        indices = {f.sujet_index for f in self.files_rel if f.cible == "sujet" and f.format == "md"}
        return max(len(indices), 1)


class EpreuveFiliereORM(Base):
    """Table de jointure many-to-many épreuve ↔ série/filière."""
    __tablename__ = "epreuve_filieres"
    __table_args__ = (UniqueConstraint("epreuve_id", "filiere", name="uq_epreuve_filiere"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    epreuve_id = Column(String, ForeignKey("epreuves.id"), nullable=False, index=True)
    filiere = Column(String, nullable=False, index=True)


class EpreuveFileORM(Base):
    """Fichier attaché à une épreuve dans le stockage objet :

    - `format='md'` : le document d'une cible (sujet ou corrigé) — au plus
      UN par (`cible`, `sujet_index`) (remplacé au ré-enregistrement) ;
    - `format='image'` : une image d'illustration insérée dans le Markdown.

    `sujet_index` distingue les multiples sujets d'une même épreuve : 0
    pour la version historique (fichier `sujet.md`/`corrige.md`), puis 1,
    2… pour les sujets supplémentaires (`sujet_1.md`…). Les images ne
    portent pas d'index (elles restent rattachées à leur cible).

    La base ne conserve que les métadonnées + `storage_key` ; le checksum
    SHA-256 sert à la détection de doublons lors de l'import massif."""

    __tablename__ = "epreuve_files"

    id = Column(String, primary_key=True, default=_uid)
    epreuve_id = Column(String, ForeignKey("epreuves.id"), nullable=False, index=True)
    cible = Column(String, nullable=False)  # sujet|corrige
    format = Column(String, nullable=False)  # md|image
    # Index du sujet pour les documents Markdown (0 = historique / sujet
    # principal). Pour les images, reste à 0 (valeur par défaut).
    sujet_index = Column(Integer, nullable=False, default=0)
    filename = Column(String, nullable=False)
    storage_key = Column(String, nullable=False, unique=True, index=True)
    mime_type = Column(String, nullable=False, default="")
    size_bytes = Column(Integer, nullable=True)
    # Dimensions des images en pixels (remplies à l'upload via Pillow ;
    # NULL pour les documents Markdown et les images non mesurables).
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    checksum_sha256 = Column(String, nullable=True, index=True)
    uploaded_at = Column(UTCDateTime, default=utc_now)

    # Au plus UN document Markdown par (epreuve, cible, sujet) : c'est
    # l'invariant que suppose `write_document` (upsert) et que lisait
    # `get_document` via `.one_or_none()` — deux lignes renvoyant un
    # MultipleResultsFound, donc un 500 sur l'écriture d'un sujet ou d'un
    # corrigé. L'index le fait garantir par le SGBD.
    #
    # Partiel (`WHERE format='md'`) car les IMAGES partagent ces colonnes
    # avec sujet_index=0 et peuvent être multiples pour une même cible.
    __table_args__ = (
        Index(
            "uq_epreuve_files_document",
            "epreuve_id",
            "cible",
            "sujet_index",
            unique=True,
            sqlite_where=text("format = 'md'"),
            postgresql_where=text("format = 'md'"),
        ),
    )


class SubscriptionORM(Base):
    """Abonnement payant. Depuis la refonte multi-classes, un abonnement
    (hors « épreuve précise ») est TOUJOURS acheté dans le cadre d'une
    classe : `classe` vaut le code de la classe visée ("ALL" = joker pour
    compatibilité). `evaluation` suit la même convention (« ALL » couvre
    toutes les évaluations de la classe)."""

    __tablename__ = "subscriptions"

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    evaluation = Column(String, nullable=False, default="ALL")
    classe = Column(String, nullable=False, default="ALL")
    filiere = Column(String, nullable=False)
    matiere = Column(String, nullable=False, default="ALL")
    annee = Column(String, nullable=False, default="ALL")
    epreuve_id = Column(String, ForeignKey("epreuves.id"), nullable=True)
    start_date = Column(UTCDateTime, default=utc_now)
    end_date = Column(UTCDateTime, nullable=False)
    statut = Column(String, default="annulee")  # active|expiree|annulee


class SauvegardeJobORM(Base):
    """Job de sauvegarde (export ou restauration) — Phase 3 du plan
    `PLAN_SAUVEGARDES.md`.

    Distinct de `ImportJobORM` : une sauvegarde se décrit par des compteurs de
    progression (octets, parties) là où un import ne compte que des fichiers.
    Réutiliser la même table aurait forcé à rendre compteurs optionnels pour
    tous les importers existants.

    Aucune migration : `create_all` au lifespan crée la table sur SQLite comme
    sur PostgreSQL.
    """

    __tablename__ = "sauvegarde_jobs"

    id = Column(String, primary_key=True, default=_uid)
    kind = Column(String, nullable=False, default="export")  # export|restore
    status = Column(String, nullable=False, default="pending")  # pending|running|done|error
    # Préfixe de stockage écrit par un export (`_sauvegardes/...`), vide pour
    # une restauration. Sert à retrouver la sauvegarde depuis la liste.
    destination = Column(String, nullable=False, default="")
    # Pour une restauration, ce qui est lu : préfixe de stockage ou dossier
    # local, selon le mode.
    source = Column(String, nullable=False, default="")
    mode = Column(String, nullable=False, default="")  # bucket|disaster (restore)
    # Compteurs de progression, mis à jour pendant la tâche de fond. L'IHM
    # n'affiche que ceux qui sont pertinents pour le `kind` en cours.
    total_fichiers = Column(Integer, nullable=False, default=0)
    fichiers_faits = Column(Integer, nullable=False, default=0)
    total_octets = Column(Integer, nullable=False, default=0)
    octets_faits = Column(Integer, nullable=False, default=0)
    partie_courante = Column(Integer, nullable=False, default=0)
    parties_total = Column(Integer, nullable=False, default=0)
    # Suivi d'exécution : quand le worker a RÉELLEMENT pris le job, ce qu'il
    # fait maintenant, et depuis combien de temps. `created_at` date la
    # demande, pas le travail — les confondre affichait une durée fausse
    # lorsqu'un job attendait son tour.
    started_at = Column(UTCDateTime, nullable=True)
    heartbeat_at = Column(UTCDateTime, nullable=True)
    phase = Column(String(40), nullable=False, default="")
    phase_started_at = Column(UTCDateTime, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    # Identité du worker qui exécute, nombre de tentatives et paramètres
    # nécessaires à une reprise après redémarrage (ex. `confirmer` pour une
    # restauration). Sans `params_json`, une restauration reprise serait
    # rejouée en essai à blanc — ou l'inverse.
    worker_id = Column(String(64), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    params_json = Column(Text, nullable=False, default="{}")
    report_json = Column(Text, nullable=False, default="{}")
    logs_json = Column(Text, nullable=False, default="[]")
    created_at = Column(UTCDateTime, default=utc_now)
    finished_at = Column(UTCDateTime, nullable=True)


class ImportJobORM(Base):
    """Job d'import massif (upload zip côté admin). Le rapport JSON
    (créées / doublons / erreurs / métadonnées manquantes) est écrit à la
    fin du traitement par la tâche de fond."""

    __tablename__ = "import_jobs"

    id = Column(String, primary_key=True, default=_uid)
    filename = Column(String, nullable=False, default="")
    status = Column(String, nullable=False, default="pending")  # pending|running|done|error
    # Même suivi d'exécution que les sauvegardes : la date de demande ne dit
    # pas quand le traitement a commencé ni combien de temps il a duré.
    started_at = Column(UTCDateTime, nullable=True)
    heartbeat_at = Column(UTCDateTime, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    # Suivi de reprise : quel worker exécute, combien de fois le job a été
    # tenté, et où retrouver l'archive source si le disque du processus a
    # disparu entre deux tentatives.
    worker_id = Column(String(64), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    params_json = Column(Text, nullable=False, default="{}")
    report_json = Column(Text, nullable=False, default="{}")
    # Lignes de journal accumulées pendant l'exécution (affichées en direct
    # par l'interface admin via polling) — liste JSON de chaînes.
    logs_json = Column(Text, nullable=False, default="[]")
    created_at = Column(UTCDateTime, default=utc_now)
    finished_at = Column(UTCDateTime, nullable=True)


class PaymentORM(Base):
    """Paiement lié à une souscription : référence agrégateur, montant,
    statut (pending/confirmed/failed) et horodatage de confirmation."""
    __tablename__ = "payments"

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    subscription_id = Column(String, ForeignKey("subscriptions.id"), nullable=False)
    provider = Column(String, default="orange")
    montant = Column(Integer, nullable=False)
    # Devise du montant : "XAF" (FCFA, agrégateur Mobile Money) ou "AK"
    # (achat réglé avec la monnaie interne — montant exprimé en AK). Les
    # agrégats financiers (revenus admin, total dépensé du profil) ne
    # comptent QUE les lignes "XAF" : un achat de 25 AK n'est pas 25 FCFA.
    monnaie = Column(String(3), nullable=False, default="XAF", server_default="XAF")
    reference_agregateur = Column(String, unique=True, nullable=False, index=True)
    statut = Column(String, default="pending")  # pending|confirmed|failed
    created_at = Column(UTCDateTime, default=utc_now)
    confirmed_at = Column(UTCDateTime, nullable=True)


class AKMouvementORM(Base):
    """Mouvement de la monnaie interne AK — JOURNAL SIGNÉ, source de vérité
    comptable du solde (`UserORM.solde_ak` n'est qu'un cache d'affichage).

    `montant` est signé : positif pour un crédit (série de connexion),
    négatif pour un débit (achat d'une formule en AK). Chaque mouvement est
    écrit dans la MÊME transaction que la mise à jour atomique du solde
    (`UPDATE users SET solde_ak = solde_ak + :delta`), jamais avec un
    `+=` Python (perte de mise à jour en cas de requêtes concurrentes)."""

    __tablename__ = "ak_mouvements"

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    montant = Column(Integer, nullable=False)
    # "connexion_j1" … "connexion_j7plus" | "achat:<plan_id>" | "ajustement_admin"
    motif = Column(String, nullable=False)
    details_json = Column(Text, nullable=False, default="{}")
    created_at = Column(UTCDateTime, default=utc_now, index=True)


class AIConversationORM(Base):
    """Discussion IA (onglet) d'un élève sur une épreuve : messages
    persistés si consentement IA accordé, sinon vide (mode éphémère)."""
    __tablename__ = "ai_conversations"

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    epreuve_id = Column(String, ForeignKey("epreuves.id"), nullable=False, index=True)
    label = Column(String, nullable=False, default="Nouvelle discussion")
    contexte = Column(Text, nullable=False, default="")
    messages_json = Column(Text, nullable=False, default="[]")
    created_at = Column(UTCDateTime, default=utc_now)
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now)


class AdminAIConversationORM(Base):
    """Discussion IA du back-office : une conversation « roulante » par
    (email admin, épreuve) — l'assistant redevient persistant entre deux
    ouvertures du tiroir. Pas de FK vers epreuves (la purge se fait
    explicitement à la suppression de l'épreuve, comme les autres tables
    qui la référencent)."""
    __tablename__ = "admin_ai_conversations"

    id = Column(String, primary_key=True, default=_uid)
    email = Column(String, nullable=False, index=True)
    epreuve_id = Column(String, nullable=False, index=True)
    label = Column(String, nullable=False, default="Discussion admin")
    messages_json = Column(Text, nullable=False, default="[]")
    created_at = Column(UTCDateTime, default=utc_now)
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now)


class ConsultationORM(Base):
    """Consultation d'une épreuve par un élève : une seule ligne par
    (utilisateur, épreuve) pour la télémétrie catalogue (historique récent)."""
    __tablename__ = "consultations"
    __table_args__ = (UniqueConstraint("user_id", "epreuve_id", name="uq_user_epreuve"),)

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    epreuve_id = Column(String, ForeignKey("epreuves.id"), nullable=False, index=True)
    consulted_at = Column(UTCDateTime, default=utc_now)


class AdminEventORM(Base):
    """Journal d'audit du back-office : chaque action admin (création,
    publication, suppression, import, login/logout...) y est tracée avec
    l'email de son auteur et un détail libre en JSON."""

    __tablename__ = "admin_events"

    id = Column(String, primary_key=True, default=_uid)
    epreuve_id = Column(String, nullable=True, index=True)
    action = Column(String, nullable=False)
    email = Column(String, nullable=False, default="")
    details = Column(Text, nullable=False, default="{}")
    created_at = Column(UTCDateTime, default=utc_now)


class NoteORM(Base):
    """Note personnelle d'un élève, liée à une épreuve (et souvent à un
    passage précis de celle-ci, conservé dans `contexte_extrait`). Le
    contenu est du Markdown : rédaction manuelle ou réponse de l'assistant
    sauvegardée telle quelle."""

    __tablename__ = "notes"

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    epreuve_id = Column(String, ForeignKey("epreuves.id"), nullable=False, index=True)
    cible = Column(String, nullable=False, default="sujet")  # sujet|corrige
    contexte_extrait = Column(Text, nullable=False, default="")
    contenu = Column(Text, nullable=False, default="")
    created_at = Column(UTCDateTime, default=utc_now)
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now)


class SignalementORM(Base):
    """Signalement d'un problème sur une épreuve par un élève (contenu
    illisible, erreur d'énoncé, corrigé manquant, image cassée, autre).
    Statut ouvert → résolu, traité dans le back-office."""

    __tablename__ = "signalements"

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    epreuve_id = Column(String, ForeignKey("epreuves.id"), nullable=False, index=True)
    motif = Column(String, nullable=False)
    message = Column(Text, nullable=False, default="")
    statut = Column(String, nullable=False, default="ouvert")  # ouvert|resolu
    created_at = Column(UTCDateTime, default=utc_now)
    resolved_at = Column(UTCDateTime, nullable=True)


class GabaritValidationORM(Base):
    """Validation d'un gabarit d'exercice paramétré (`app/gabarits/*.json`)
    par un enseignant. Liée au HASH du contenu : si le fichier change, le hash
    ne correspond plus et le gabarit cesse d'être montré aux élèves tant qu'il
    n'est pas revalidé. Seuls les gabarits validés sont publics."""

    __tablename__ = "gabarit_validations"

    gabarit_id = Column(String, primary_key=True)
    hash_contenu = Column(String, nullable=False)
    valide_par = Column(String, nullable=False)  # e-mail de l'admin
    valide_le = Column(UTCDateTime, default=utc_now)


class GabaritSignalementORM(Base):
    """Signalement d'une variante fautive d'un gabarit : le couple
    (gabarit, graine) retrouve exactement l'énoncé vu par l'élève. Supprimé
    avec le compte."""

    __tablename__ = "gabarit_signalements"

    id = Column(String, primary_key=True, default=_uid)
    gabarit_id = Column(String, nullable=False, index=True)
    graine = Column(Integer, nullable=False)
    user_id = Column(String, nullable=False, index=True)  # sans clé étrangère : la suppression de compte purge ces lignes explicitement
    message = Column(Text, nullable=False, default="")
    statut = Column(String, nullable=False, default="ouvert")  # ouvert|resolu
    created_at = Column(UTCDateTime, default=utc_now)
    resolved_at = Column(UTCDateTime, nullable=True)


class ReferentielOptionORM(Base):
    """Option d'une liste énumérative du référentiel (chantier « paramètres
    à valeurs discrètes reconfigurables ») : `scope` nomme la liste (niveau,
    classe, evaluation, matiere, session, serie), `code` est la valeur
    canonique stockée sur les épreuves et `label` le libellé affiché (repli
    sur `code` si absent). Seedée au démarrage depuis `core/referentiel.py`,
    puis alimentée par l'onglet « Paramètres » du back-office et par l'usage
    (auto-ajout d'une matière/série/session saisie hors liste)."""

    __tablename__ = "referentiel_options"
    __table_args__ = (UniqueConstraint("scope", "code", name="uq_referentiel_scope_code"),)

    id = Column(String, primary_key=True, default=_uid)
    scope = Column(String, nullable=False, index=True)
    code = Column(String, nullable=False)
    label = Column(String, nullable=True)
    position = Column(Integer, nullable=False, default=0)
    created_at = Column(UTCDateTime, default=utc_now)


class NotificationORM(Base):
    """Notification diffusée à TOUS les utilisateurs (bandeau + cloche dans
    le menu). Gérée depuis l'onglet Notifications du back-office : création,
    modification, activation/désactivation (une notification inactive reste
    stockée mais n'est plus exhibée), suppression. `epreuve_id` lie la
    notification à une épreuve pour que la cloche puisse proposer
    d'y aller directement (cas « publication d'une nouvelle épreuve »).

    La lecture est suivie PAR UTILISATEUR dans `NotificationReadORM` — la
    cloche affiche le nombre de notifications non lues. Les lignes de lecture
    sont purgées à la suppression du compte (droit à l'effacement)."""

    __tablename__ = "notifications"

    id = Column(String, primary_key=True, default=_uid)
    titre = Column(String, nullable=False)
    message = Column(Text, nullable=False, default="")
    type = Column(String(32), nullable=False, default="information")  # information|nouvelle_epreuve|modification|maintenance
    epreuve_id = Column(String, ForeignKey("epreuves.id"), nullable=True, index=True)
    actif = Column(Boolean, nullable=False, default=True)
    created_at = Column(UTCDateTime, default=utc_now)
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now)


class NotificationReadORM(Base):
    """Marqueur « lu par l'utilisateur » d'une notification : une ligne par
    (notification, utilisateur). L'absence de ligne = non lue, la cloche
    l'affiche en surbrillance jusqu'au passage « marquer comme lue »."""

    __tablename__ = "notification_reads"
    __table_args__ = (
        UniqueConstraint("notification_id", "user_id", name="uq_notification_user"),
    )

    notification_id = Column(String, ForeignKey("notifications.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    read_at = Column(UTCDateTime, default=utc_now)


def to_dict(obj) -> dict:
    """Colonnes d'une ligne ORM sous forme de dict (réponses JSON des listes simples)."""
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}


class AvatarORM(Base):
    """Photo de profil (WebP 256 px, ~10-20 Ko) stockée en base : supprimée avec le compte,
    sans toucher au stockage objet."""

    __tablename__ = "avatars"

    user_id = Column(String, ForeignKey("users.id"), primary_key=True)
    data = Column(LargeBinary, nullable=False)
    updated_at = Column(UTCDateTime, default=utc_now, nullable=False)


class PlanORM(Base):
    """Formule d'abonnement vendue (modifiable depuis l'admin). `scope` dit
    ce que la formule débloque (epreuve, matiere_annee, matiere, annee,
    filiere) ; plusieurs formules peuvent partager un scope (durées/prix
    différents). Aucune clé étrangère : supprimer une formule ne touche pas
    aux abonnements existants (ils gardent leurs dates et leur montant)."""

    __tablename__ = "plans"

    id = Column(String, primary_key=True, default=_uid)
    scope = Column(String, nullable=False, index=True)
    libelle = Column(String, nullable=False)
    libelle_en = Column(String, nullable=False, default="")
    description = Column(String, nullable=False, default="")
    description_en = Column(String, nullable=False, default="")
    prix = Column(Integer, nullable=False)  # FCFA
    # Prix équivalent en AK (monnaie interne). NULL = formule non payable en
    # AK (l'élève doit passer par l'agrégateur Mobile Money). Saisi par
    # l'admin, jamais calculé depuis `prix` : le ratio est une décision
    # commerciale, pas une règle du code.
    prix_ak = Column(Integer, nullable=True)
    duree_jours = Column(Integer, nullable=False, default=365)
    actif = Column(Boolean, nullable=False, default=True)
    ordre = Column(Integer, nullable=False, default=0)


class EvenementORM(Base):
    """Événement du calendrier officiel (examen, résultats, inscription),
    saisi par l'admin : aucune date n'est codée en dur."""

    __tablename__ = "evenements"

    id = Column(String, primary_key=True, default=_uid)
    titre = Column(String, nullable=False)
    type = Column(String, nullable=False, default="examen")  # examen|resultats|inscription
    evaluation = Column(String, nullable=False, default="")  # BAC, BEPC… ou vide = tous
    date_debut = Column(String, nullable=False)  # AAAA-MM-JJ
    date_fin = Column(String, nullable=False, default="")
    lien_officiel = Column(String, nullable=False, default="")
    visible = Column(Boolean, nullable=False, default=True)


class EssaiORM(Base):
    """Essai d'un élève sur une épreuve (examen blanc, ou « à revoir » si
    `note` est vide). Sert à l'historique, aux moyennes par matière et au
    calcul de la révision espacée (aucune table de planning)."""

    __tablename__ = "essais"

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    epreuve_id = Column(String, ForeignKey("epreuves.id"), nullable=False, index=True)
    note = Column(Float, nullable=True)  # sur 20
    duree_s = Column(Integer, nullable=True)
    created_at = Column(UTCDateTime, default=utc_now, index=True)


# ---------------------------------------------------------------------------
# Générateur d'épreuves (cahier V4.10) — parties, métadonnées de classe et
# banque d'exercices. Les MATIÈRES, CLASSES et SPÉCIALITÉS ne sont PAS
# dupliquées ici : elles vivent dans `referentiel_options` (scopes matiere,
# classe, serie). Seules les notions absentes du référentiel ont une table.
# ---------------------------------------------------------------------------


class BanquePartieORM(Base):
    """Une partie d'une matière (« Partie A — Acides ») : deux exercices d'une
    même épreuve ne peuvent pas venir de la même partie (règle 4.a), sauf
    exceptions (partie unique, P < N, P > N).

    `matiere` est le CODE du scope `matiere` du référentiel, sans clé
    étrangère : le renommage d'une matière est propagé explicitement par
    l'endpoint admin, qui réécrit aussi `banque_exercices.matieres_json`
    (aucune FK ne pointe vers `referentiel_options` ailleurs dans le projet)."""

    __tablename__ = "banque_parties"
    __table_args__ = (UniqueConstraint("matiere", "nom", name="uq_banque_partie_nom"),)

    id = Column(String, primary_key=True, default=_uid)
    matiere = Column(String, nullable=False, index=True)
    nom = Column(String, nullable=False)
    ordre = Column(Integer, nullable=False, default=0)
    created_at = Column(UTCDateTime, default=utc_now)


class BanqueClasseMetaORM(Base):
    """Paramètres propres à une classe du référentiel (cahier 3.2.c) :
    présence d'un examen et obligation de spécialité. La CHAÎNE DE RANG n'est
    pas stockée — elle se déduit de l'ordre de `referentiel_options`, seule
    source de vérité : un cycle est donc structurellement impossible.

    Une ligne absente vaut « sans examen, spécialité facultative » : la table
    ne contient que les exceptions configurées par l'admin."""

    __tablename__ = "banque_classes_meta"

    classe = Column(String, primary_key=True)  # code du scope classe
    a_examen = Column(Boolean, nullable=False, default=False, server_default="0")
    specialite_obligatoire = Column(Boolean, nullable=False, default=False, server_default="0")
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now)


class BanqueExerciceORM(Base):
    """Un exercice de la banque : sujet + corrigé INDISSOCIABLES, classé par
    matière (multi), classe (multi), spécialité (multi), partie et session.

    Contenu Markdown en base : c'est une EXCEPTION ASSUMÉE à la règle posée
    pour `EpreuveORM` (qui garde ses documents dans le stockage objet). Un
    exercice fait quelques lignes, il est filtré et trié en base par milliers ;
    passer par le stockage objet imposerait N lectures réseau par génération
    d'épreuve. Les images, elles, restent des fichiers (non gérées ici).

    Multi-valeurs en JSON plutôt qu'en tables de jointure : ces listes sont
    courtes et toujours lues en bloc avec l'exercice.
    - `matieres_json` : codes du scope matiere ;
    - `classes_json`  : codes du scope classe ;
    - `series_json`   : codes du scope serie, ou la constante « SPECIAL:Aucune »
      (universel, cf. règle 4.d).

    `session` : 1-based dans la liste des séquences du référentiel, ou NULL
    pour un exercice hors séquence (éligible aux examens seulement)."""

    __tablename__ = "banque_exercices"

    id = Column(String, primary_key=True, default=_uid)
    sujet = Column(Text, nullable=False)
    corrige = Column(Text, nullable=False, default="")
    partie_id = Column(String, ForeignKey("banque_parties.id"), nullable=False, index=True)
    session = Column(Integer, nullable=True)
    niveau_intrinseque = Column(String(8), nullable=False, default="Moyen")
    tag_examen = Column(Boolean, nullable=False, default=False, server_default="0")
    actif = Column(Boolean, nullable=False, default=True, server_default="1")
    matieres_json = Column(Text, nullable=False, default="[]")
    classes_json = Column(Text, nullable=False, default="[]")
    series_json = Column(Text, nullable=False, default="[]")
    created_at = Column(UTCDateTime, default=utc_now)
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now)


class BanqueGenerationORM(Base):
    """Une épreuve composée pour un élève : les exercices retenus, dans
    l'ordre de l'épreuve, et les paramètres demandés.

    `exercices_json` : instantané des exercices retenus — identifiant, énoncé
    et corrigé — dans l'ordre de l'épreuve (cet ordre EST la numérotation du
    sujet et du corrigé, 4.j). L'instantané rend une épreuve déjà composée
    lisible même si l'exercice est ensuite modifié ou supprimé de la banque.

    `signature` : empreinte de la combinaison (multiensemble trié des
    identifiants, JSON) qui porte la garantie d'unicité par utilisateur (4.i).
    Elle est stockée pour que cette garantie ne force plus à relire
    `exercices_json` — donc tout le texte de l'historique — à chaque
    génération (incident egress Supabase de décembre 2026).

    Pas de FK vers `users` : l'historique doit survivre à la suppression d'un
    compte (audit technique), d'où un `user_id` en texte."""

    __tablename__ = "banque_generations"
    __table_args__ = (Index("ix_banque_generations_user_created", "user_id", "created_at"),)

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, nullable=False, index=True)
    params_json = Column(Text, nullable=False, default="{}")
    exercices_json = Column(Text, nullable=False, default="[]")
    # NULL pour les générations antérieures à la colonne : elles ne participent
    # plus à l'unicité (règle souple) mais restent lisibles et purgeables.
    signature = Column(Text, nullable=True)
    created_at = Column(UTCDateTime, default=utc_now, index=True)


class BanqueJournalORM(Base):
    """Journal TECHNIQUE du générateur (cahier 7.1) : générations,
    relâchements de la règle des 50 %, épreuves incomplètes, saturations
    d'unicité et purges d'historique. Consultable par l'administration
    seulement — jamais affiché à l'élève (le cahier impose le silence total).

    Pas de FK vers `users` : le journal est un historique d'exploitation, il
    doit rester lisible après la suppression d'un compte."""

    __tablename__ = "banque_journal"
    __table_args__ = (Index("ix_banque_journal_type_created", "type", "created_at"),)

    id = Column(String, primary_key=True, default=_uid)
    user_id = Column(String, nullable=False, index=True)
    generation_id = Column(String, nullable=False, index=True)
    type = Column(String(32), nullable=False, index=True)
    params_json = Column(Text, nullable=False, default="{}")
    details_json = Column(Text, nullable=False, default="{}")
    created_at = Column(UTCDateTime, default=utc_now, index=True)


class BanqueImageORM(Base):
    """Illustration (figure, graphique, schéma) insérée dans un exercice de la
    Banque. Le Markdown de l'exercice référence `/api/banque/images/{id}` ;
    l'objet binaire vit dans le stockage objet, la base ne garde que les
    métadonnées (comme pour `EpreuveFileORM`)."""

    __tablename__ = "banque_images"

    id = Column(String, primary_key=True, default=_uid)
    filename = Column(String, nullable=False)
    storage_key = Column(String, nullable=False, unique=True, index=True)
    mime_type = Column(String, nullable=False, default="")
    size_bytes = Column(Integer, nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    uploaded_at = Column(UTCDateTime, default=utc_now, index=True)
