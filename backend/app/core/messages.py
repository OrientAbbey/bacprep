"""Traduction des messages d'erreur HTTP du serveur (corps `{"detail": "..."}`).

Le français est la langue source (chaînes écrites dans les routeurs). Quand le client demande l'anglais
(`Accept-Language: en`), le gestionnaire d'erreurs de `main.py` remplace le message par sa version ci-dessous.
Un message absent du dictionnaire reste en français ; `tests/test_messages_http.py` garantit qu'aucun message
statique des routeurs n'est oublié."""
from __future__ import annotations

EN: dict[str, str] = {
    "Confirmation invalide": "Invalid confirmation",
    "Confirmation expirée — redemande l'action à l'assistant": "Confirmation expired — ask the assistant for the action again",
    "Cette confirmation appartient à un autre administrateur": "This confirmation belongs to another administrator",
    "Cette action a déjà été exécutée": "This action has already been carried out",
    "Le passage transmis ne correspond pas à cette épreuve.": "The passage provided does not match this exam.",
    "Limite quotidienne de questions à l'assistant atteinte — reviens demain.": "Daily limit of assistant questions reached — come back tomorrow.",
    "L'assistant est très sollicité aujourd'hui — réessaie demain.": "The assistant is very busy today — try again tomorrow.",
    "Tu as atteint ta limite quotidienne d'utilisation de l'assistant — reviens demain.": "You have reached your daily assistant usage limit — come back tomorrow.",
    "L'assistant IA est momentanément indisponible": "The AI assistant is temporarily unavailable",
    "Fichier trop volumineux (5 Mo max)": "File too large (5 MB max)",
    "statut invalide": "invalid status",
    "Un sujet (document Markdown) est obligatoire pour publier": "A paper (Markdown document) is required to publish",
    "Au moins une série est requise pour publier": "At least one series is required to publish",
    "cible doit être 'sujet' ou 'corrige'": "target must be 'sujet' or 'corrige'",
    "Seuls les fichiers Markdown (.md) sont acceptés": "Only Markdown (.md) files are accepted",
    "Le fichier doit être encodé en UTF-8": "The file must be UTF-8 encoded",
    "Fichier introuvable": "File not found",
    "Conversation introuvable.": "Conversation not found.",
    "Photo introuvable": "Photo not found",
    "Trop d'envois de photo — réessaie dans une heure": "Too many photo uploads — try again in an hour",
    "Trop de demandes à l'assistant — réessaie dans quelques minutes": "Too many assistant requests — try again in a few minutes",
    "Cette épreuve est déjà publiée : le texte généré par une IA doit d'abord être relu. Génère dans un brouillon.": "This exam is already published: AI-generated text must be reviewed first. Generate into a draft.",
    "Aucun fournisseur d'IA n'est configuré : la génération d'exercices est indisponible.": "No AI provider is configured: exercise generation is unavailable.",
    "Trop de tentatives de connexion — réessaie dans quelques minutes": "Too many sign-in attempts — try again in a few minutes",
    "Trop de tentatives — réessaie dans une minute": "Too many attempts — try again in a minute",
    "Trop de questions à l'assistant — réessaie dans quelques minutes": "Too many questions to the assistant — try again in a few minutes",
    "Trop de tentatives — réessaie plus tard": "Too many attempts — try again later",
    "Photo trop volumineuse (2 Mo maximum)": "Photo too large (2 MB maximum)",
    "Format non pris en charge : envoie une photo JPEG, PNG ou WebP": "Unsupported format: send a JPEG, PNG or WebP photo",
    "Les images animées ne sont pas acceptées": "Animated images are not accepted",
    "Photo trop grande (4 096 pixels maximum par côté)": "Photo too large (4,096 pixels maximum per side)",
    "Photo trop petite (64 pixels minimum par côté)": "Photo too small (64 pixels minimum per side)",
    "Stockage indisponible pour le moment — réessaie": "Storage unavailable right now — try again",
    "Épreuve introuvable.": "Exam not found.",
    "Conversation pleine : commence une nouvelle conversation.": "Conversation full: start a new conversation.",
    "Le fichier doit être une archive .zip": "The file must be a .zip archive",
    "Archive trop volumineuse (200 Mo max)": "Archive too large (200 MB max)",
    "Contenu décompressé trop volumineux (200 Mo max)": "Unpacked content too large (200 MB max)",
    "Archive zip invalide ou chiffrée": "Invalid or encrypted zip archive",
    "Job introuvable": "Job not found",
    "ADMIN_TOKEN non configuré côté serveur": "ADMIN_TOKEN is not configured on the server",
    "ADMIN_TOKEN d'exemple refusé en production": "The example ADMIN_TOKEN is refused in production",
    "Jeton invalide": "Invalid token",
    "ADMIN_ROOT non configuré côté serveur": "ADMIN_ROOT is not configured on the server",
    "Adresse e-mail non autorisée": "Email address not authorised",
    "Signalement introuvable": "Report not found",
    "Exercice introuvable": "Exercise not found",
    "Gabarit introuvable": "Template not found",
    "Cet exercice est momentanément indisponible": "This exercise is temporarily unavailable",
    "Trop de demandes d'exercices — réessaie dans quelques minutes": "Too many exercise requests — try again in a few minutes",
    "Trop de signalements — réessaie plus tard": "Too many reports — try again later",
    "Tu as déjà signalé cette variante — elle est en attente de traitement.": "You have already reported this variant — it is awaiting review.",
    "Le contrôle automatique de ce gabarit a échoué : il ne peut pas être validé.": "This template failed its automatic check: it cannot be validated.",
    "Utilisateur introuvable": "User not found",
    "Un compte admin ne peut pas être banni (une révocation d'admin le bannit d'abord)": "An admin account cannot be banned (revoking admin rights bans them first)",
    "Un compte admin ne peut pas être supprimé (révocation d'admin obligatoire d'abord)": "An admin account cannot be deleted (admin rights must be revoked first)",
    "Seul l'admin root peut promouvoir ou révoquer un admin": "Only the root admin can promote or revoke an admin",
    "Cet utilisateur est déjà administrateur": "This user is already an administrator",
    "Le compte admin root ne peut pas être révoqué": "The root admin account cannot be revoked",
    "Cet utilisateur n'est pas administrateur": "This user is not an administrator",
    "Notification introuvable": "Notification not found",
    "Formule introuvable": "Plan not found",
    "code vide": "empty code",
    "Cette option existe déjà pour ce scope": "This option already exists for this scope",
    "Option introuvable": "Option not found",
    "Cette valeur existe déjà pour ce scope": "This value already exists for this scope",
    "Cette valeur est utilisée par des épreuves — modifiez le libellé (label) plutôt que le code, ou supprimez puis recréez l'option.": "This value is used by exams — change the label rather than the code, or delete then recreate the option.",
    "Un essai à blanc ne se confirme pas": "A dry run is not confirmed",
    "Une restauration en écriture exige une confirmation explicite (relancez avec confirme=true après avoir lu le rapport d'essai).": "A write restore requires explicit confirmation (relaunch with confirme=true after reading the dry-run report).",
    "Job de sauvegarde introuvable": "Backup job not found",
    "Clé de sauvegarde invalide": "Invalid backup key",
    "Pièce de sauvegarde introuvable": "Backup part not found",
    "Le backend ne sait pas servir ce téléchargement": "The backend cannot serve this download",
    "Le backend ne sait pas énumérer les clés": "The backend cannot list the keys",
    "Sauvegarde introuvable": "Backup not found",
    "Discussion introuvable": "Conversation not found",
    "Cette épreuve ne peut plus être utilisée pour le moment (elle a peut-être été retirée par ton équipe).": "This exam can no longer be used for now (it may have been withdrawn by your team).",
    "Tu as refusé le stockage de tes conversations IA — modifie ton choix dans ton profil.": "You declined the storage of your AI conversations — change your choice in your profile.",
    "epreuve_id requis pour une question éphémère": "epreuve_id is required for a temporary question",
    "Tu as refusé le stockage de tes conversations IA — modifie ton choix dans ton profil pour retrouver tes discussions.": "You declined the storage of your AI conversations — change your choice in your profile to get your conversations back.",
    "Non authentifié": "Not authenticated",
    "Connexion simulée désactivée (AUTH_MODE != mock)": "Simulated login disabled (AUTH_MODE != mock)",
    "Connexion simulée désactivée en production": "Simulated login disabled in production",
    "Compte suspendu — contacte l'équipe via ta page profil ou par e-mail.": "Account suspended — contact the team via your profile page or by email.",
    "GOOGLE_CLIENT_ID non configuré côté serveur": "GOOGLE_CLIENT_ID is not configured on the server",
    "Jeton Google invalide": "Invalid Google token",
    "Adresse e-mail Google non vérifiée": "Google email address not verified",
    "Notification inaccessible": "Notification not accessible",
    "Épreuve introuvable": "Exam not found",
    "Accès non autorisé — un abonnement est requis": "Access denied — a subscription is required",
    "Session admin invalide ou expirée": "Invalid or expired admin session",
    "Connecte-toi pour consulter cette épreuve payante": "Log in to view this paid exam",
    "Tu as refusé le stockage de tes conversations IA — révoque ou modifie ton choix dans ton profil.": "You declined the storage of your AI conversations — revoke or change your choice in your profile.",
    "Tu as refusé le stockage de tes notes — révoque ou modifie ton choix dans ton profil.": "You declined the storage of your notes — revoke or change your choice in your profile.",
    "Motif de signalement inconnu": "Unknown report reason",
    "Tu as déjà signalé ce problème sur cette épreuve — il est en attente de traitement.": "You have already reported this problem on this exam — it is awaiting review.",
    "Note introuvable": "Note not found",
    "Webhook de paiement non configuré (PAYMENT_WEBHOOK_SECRET absent)": "Payment webhook not configured (PAYMENT_WEBHOOK_SECRET missing)",
    "epreuve_id requis pour ce type d'abonnement": "epreuve_id is required for this subscription type",
    "Cette épreuve n'a aucune série associée": "This exam has no associated series",
    "filiere requise": "filiere is required",
    "classe requise : un abonnement est acheté dans le cadre d'une classe": "classe is required: a subscription is bought within a class",
    "matiere et annee requises": "matiere and annee are required",
    "matiere requise": "matiere is required",
    "annee requise": "annee is required",
    "scope inconnu": "unknown scope",
    "Formule inconnue ou désactivée": "Unknown or deactivated plan",
    "Cette sélection est déjà accessible (gratuite ou déjà abonnée)": "This selection is already accessible (free or already subscribed)",
    "Simulation de paiement désactivée en production": "Payment simulation disabled in production",
    "Paiement introuvable": "Payment not found",
    "Webhook de paiement non configuré": "Payment webhook not configured",
    "Notification trop ancienne (timestamp invalide ou rejoué)": "Notification too old (invalid or replayed timestamp)",
    "Signature de webhook invalide": "Invalid webhook signature",
    "Montant incohérent avec le paiement enregistré": "Amount inconsistent with the recorded payment",
    "Abonnement introuvable": "Subscription not found",
}


# Notifications AUTOMATIQUES : titre stocké en français (constante unique, utilisée par le code qui crée la
# notification), traduit à la lecture. Table distincte de `EN` : ce ne sont pas des messages d'erreur HTTP.
TITRE_PUBLICATION = "Nouvelle épreuve disponible"
EN_NOTIFICATIONS: dict[str, str] = {TITRE_PUBLICATION: "New exam available"}


def traduire_notification(titre: str, accept_language: str | None) -> str:
    """Titre d'une notification dans la langue du lecteur ; un titre écrit à la main par un admin reste tel quel."""
    if accept_language and accept_language.lower().startswith("en"):
        return EN_NOTIFICATIONS.get(titre, titre)
    return titre


def traduire(detail: str, accept_language: str | None) -> str:
    """Version anglaise de `detail` si la langue demandée est l'anglais, sinon `detail` inchangé."""
    if accept_language and accept_language.lower().startswith("en"):
        return EN.get(detail, detail)
    return detail
