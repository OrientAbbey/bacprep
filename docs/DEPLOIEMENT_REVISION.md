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

## Fournisseurs d'IA et élèves mineurs — à vérifier avant diffusion large
**Décision du 01/11/2026 : Gemini est OPTIONNEL et désactivé par défaut** (`GEMINI_ENABLED=true` + `GEMINI_API_KEY` pour l'activer), en
attendant la vérification ci-dessous. Sans lui, le Tuteur IA et la description d'image passent par **Groq** : les images sont lues par
les modèles de vision de `GROQ_VISION_MODELS` (défaut `qwen/qwen3.8-27b`, essayés en premier même s'ils ne figurent pas dans
`GROQ_MODELS`), et une description d'image n'utilise QUE des modèles de vision (jamais de repli sur un modèle texte seul, qui l'inventerait).
Une description peut aussi être rédigée à la main dans l'éditeur.
**Cascade (03/11/2026)** : Groq → **Cloudflare Workers AI** → **OpenRouter** (`:free`), chacun optionnel et ignoré sans clé (Cloudflare : clé ET
`CLOUDFLARE_ACCOUNT_ID`). Rien n'a été appelé pour de vrai : **à vérifier avec de vrais comptes avant de s'y fier** — (1) les identifiants de modèles par
défaut de Cloudflare (`@cf/openai/gpt-oss-20b`, `@cf/openai/gpt-oss-120b`, `@cf/meta/llama-3.2-11b-vision-instruct`) et d'OpenRouter
(`qwen/qwen3.8-27b:free`), que `*_MODELS` / `*_VISION_MODELS` permettent de corriger sans toucher au code ; (2) que le modèle de vision de Cloudflare est
utilisable sans accepter de licence préalable ; (3) que OpenRouter honore bien `provider.data_collection: deny` (envoyé à chaque requête) et
accepte les images sur le modèle choisi (aucun modèle de vision par défaut) ; (4) les conditions de chaque fournisseur pour des utilisateurs mineurs.
**Frugalité en jetons (03/11/2026)** : `LLM_MAX_IMAGES` (défaut **1**, qui était 3 en dur), cache en mémoire des réponses aux premières questions identiques
(`LLM_CACHE_TTL_SECONDS`, défaut 24 h, 500 entrées au plus, vidé à chaque redémarrage ; clé = épreuve + passage + question normalisée + images réellement transmises ;
jamais de réponse simulée, de flux interrompu ni de question de suivi), plafond de jetons par élève (`LLM_DAILY_TOKENS_PER_USER`, désactivé par défaut) et **mesure**
(`GET /api/admin/diagnostic/ia` : jetons du jour par fournisseur, déclarés ou estimés, succès/échecs du cache). **À faire après quelques jours de vraie utilisation** : lire
cette mesure et ajuster les plafonds. Constat : les plafonds actuels (60 questions par élève et 1 500 par jour au total) sont très au-dessus de ce que les paliers gratuits
supportent (≈ 80 questions de texte par jour et par modèle chez Groq) ; ils protègent contre l'abus, pas contre l'épuisement des quotas. Les jetons déclarés par chaque
fournisseur (`usage`) n'ont pas été vus sur de vrais appels : sans eux, l'estimation (≈ 4 caractères par jeton, images non comptées) s'affiche à part.
Alternatives gratuites étudiées le 02/11/2026 (22 offres, limites en JETONS, politiques de données) : `docs/ALTERNATIVES_IA_GRATUITES.md`.

Point relevé le 30/10/2026 (ce n'est pas un avis juridique) :
- Les conditions complémentaires de l'API Gemini (`https://ai.google.dev/gemini-api/terms`) interdisent d'utiliser le service dans une
  application « dirigée vers » ou « susceptible d'être utilisée par » des personnes de moins de 18 ans, sans exception pour l'éducation
  que nous ayons trouvée ; sur le palier gratuit, Google réutilise les contenus envoyés et des relecteurs humains peuvent les lire.
- Les conditions de Groq (`https://console.groq.com/docs/legal/services-agreement`) exigent que le titulaire du compte ait 18 ans ;
  Groq n'entraîne pas de modèle sur les données clients et propose un réglage « zéro rétention » (Console → Data Controls).
- BacPrep s'adresse à des élèves du secondaire, dont beaucoup sont mineurs, et envoie leurs questions à ces fournisseurs. À faire :
  obtenir une confirmation écrite de Google (ou passer par un offre dont les conditions l'autorisent), activer la zéro rétention chez Groq,
  et le dire dans la politique de confidentialité.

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
