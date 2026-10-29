# Déploiement de la révision 2026-10

## Avant
1. Sauvegarde : export depuis l'admin → onglet « Sauvegardes » (voir `docs/PLAN_SAUVEGARDES.md`).
2. Vérifier sur Render : `DEMO_MODE=false`, `AUTH_MODE=google`, `ENV=prod`.

## Migrations
Automatiques et idempotentes au démarrage (aucune action manuelle) :
tables `plans` et `llm_usage`, colonne `subscriptions.plan_id`, index composites.
Les 5 formules d'origine sont créées si la table `plans` est vide (400 / 800 / 2000 / 3500 / 6000 FCFA).

## Variables (toutes optionnelles — voir `render.yaml`)
`TRUSTED_IP_HEADER`, `LLM_DAILY_PER_USER`, `LLM_DAILY_GLOBAL`, `CSP_ENFORCE`, `PUBLIC_BASE_URL`.

## Photos de profil
- Chaque photo est un objet `avatars/<id utilisateur>.webp` (carré 256×256) dans **le même bucket Tigris** que les fichiers d'épreuves ;
  elle est servie par `/api/avatars/<id>?v=<version>&sig=<signature>` (URL signée avec `FILE_URL_SECRET`, ETag). **Aucune nouvelle variable obligatoire.**
- `AVATAR_RATE_LIMIT=0` désactive la limite d'envois (10 par heure et par compte) : c'est un interrupteur de **test**, ne pas le définir en production.
- Ce limiteur est **en mémoire** : il est donc propre à chaque processus (redémarrage = compteur remis à zéro ; plusieurs instances = limite multipliée).
- Les **sauvegardes** (onglet « Sauvegardes ») ne couvrent que le catalogue d'épreuves : **ni les comptes ni les photos** n'y sont. Les photos
  vivent dans le bucket (à sauvegarder avec lui) ; l'export RGPD d'un compte les inclut et la suppression du compte les purge.

## Après (5 minutes)
1. Connexion admin : se connecter d'abord avec Google (compte admin), puis saisir le jeton.
2. Ouvrir `/api/admin/diagnostic/ip` : `ip_retenue` doit être **votre** IP, sinon changer `TRUSTED_IP_HEADER`.
3. Onglet « Formules » : contrôler les 5 formules (textes anglais optionnels).
4. Surveiller les logs « Violation CSP » quelques jours, puis `CSP_ENFORCE=true`.
5. Moniteur gratuit (ex. UptimeRobot, toutes les 5 min) sur `/api/health/deep` : limite la mise en veille
   de Render et garde la base active.

## Pilote PostgreSQL
Le projet utilise `psycopg` (v3, `psycopg[binary]`) : aucune action requise, l'URL fournie par Supabase
(`postgresql://…`) est adaptée automatiquement. Si vous gardiez `psycopg2-binary` dans un environnement local,
installez `pip install -r backend/requirements.txt`.

## Retour arrière
Les nouvelles tables/colonnes sont additives : revenir au commit précédent suffit (elles sont ignorées).
