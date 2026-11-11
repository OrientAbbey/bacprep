# Journal des modifications

## 2026-10 — Révision sécurité, performance, UX et nouvelles fonctions

### Sécurité
- Connexion admin : exige une session Google dont l'email est admin **et** `ADMIN_TOKEN`
  (l'email du corps de requête est ignoré). Le formulaire n'a plus de champ e-mail.
- Rate-limit : `True-Client-IP` (forgeable) n'est plus lu ; `TRUSTED_IP_HEADER` configurable ;
  `GET /api/admin/diagnostic/ip` pour vérifier le réglage après déploiement.
- Assistant IA : plafonds quotidiens par utilisateur et globaux (table `llm_usage`),
  réponses dans la langue de l'interface, niveau réel de l'épreuve dans le prompt.
- CSP en `report-only` (`CSP_ENFORCE=true` pour l'appliquer), endpoint `/api/csp-report`.
- Webhook de paiement : confirmation atomique, montant obligatoire.
- Journaux : `?token=` et e-mails masqués. WebSocket : vérification de l'`Origin`.
- Alerte admin et bouton de simulation masqué si `DEMO_MODE` hors développement.

### Fonctions
- Interface FR/EN (socle léger, anglais chargé à la demande) : header, footer, accueil,
  connexion, abonnement, catalogue, « Mes données », pages légales, 404.
- Formules d'abonnement gérées depuis l'admin (onglet « Formules ») : créer, modifier,
  masquer, supprimer (archivage si déjà achetée). Prix et durée copiés à l'achat ;
  la validité court depuis le paiement.
- Catalogue regroupé par matière (années en pastilles) + `GET /api/epreuves/groupes`.
- Assistant admin global (panneau flottant, tous les onglets) : lecture automatique,
  modifications proposées puis confirmées par un clic (jeton signé à usage unique).
- Profil : export JSON et suppression de compte en libre-service.
- Pages `/confidentialite` et `/conditions` (modèle de départ à faire valider).

### Performance
- Cache mémoire des documents Markdown, écritures limitées sur `/auth/me` et la consultation,
  index composites, recherche échappée, `/api/health/deep`, cache `immutable` des assets.
- Pages lourdes en lazy (première charge ≈ 243 → ≈ 136 ko gzip), polices KaTeX woff2 seules,
  écran explicatif au réveil du serveur gratuit.

### UI / UX
- Polices IBM Plex / Source Serif réellement chargées (auto-hébergées), contraste de l'or corrigé.
- Favicon, manifest, aperçus de partage (titre/description injectés côté serveur), sitemap.
- Barre latérale de l'admin « Épreuves » : hauteur plafonnée, défilement interne, regroupement par matière.

### Qualité / DevOps
- CI GitHub Actions (pytest, ruff, pip-audit, vitest, build, gitleaks), Dependabot.
- `pytest.ini`, dépendances de dev séparées, documents déplacés dans `docs/`.

### Vérifié en conditions réelles (complément)
- Suite backend (313 tests) sur **PostgreSQL 16**, rejouable ; migration d'une base créée par l'ancien code
  (abonnement existant conservé, formules/colonne/index créés).
- **Playwright** (Chromium bureau + mobile) sur PostgreSQL : 52 vérifications — parcours FR/EN, catalogue,
  lecteur, paywall, abonnement, profil, admin, assistants (via un faux LLM compatible OpenAI), 0 erreur JS,
  0 violation CSP. Même parcours sur un **stockage S3** (moto) : 22 objets écrits.
- **axe-core** : 0 violation grave sur 12 écrans × (bureau, mobile).
- Corrigés grâce à ces tests : labels de connexion non reliés aux champs, badge « 9 » pour un compte neuf,
  contraste de l'or, `tablist` invalide, chunk `markdown` préchargé (première charge ≈ 98 ko gzip).
- Traduction FR/EN étendue : catalogue, filtres, consentement, notifications, dialogues, lecteur, signalement.
- Assistant élève : consigne de périmètre (épreuve et matière uniquement).

### Compléments (2e passe)
- **Assistant élève** : le passage « contexte » est vérifié côté serveur (≥ 80 % de ses mots présents dans
  l'épreuve, sinon 422) à la création/mise à jour d'une discussion et en voie éphémère.
- **Traduction FR/EN complète** : élève et console admin (≈ 560 textes), dates et heures selon la langue,
  messages d'erreur du serveur (`core/messages.py`, `Accept-Language`) ; tests de parité et de couverture.
- **`render.yaml`** contient toutes les variables de `backend/.env.example` (test de dérive).
- **Nettoyage** : code mort supprimé (classes/fonctions orphelines), scripts et rapports d'audit périmés
  retirés, fichier de tests fourre-tout scindé par thème, commentaires d'historique supprimés, boucle de flux
  des deux assistants mutualisée (`lib/streamWithRetry`, 10 tests), composants de chat partagés, lint élargi
  (ruff B/SIM/UP/C4/PIE, `noUnusedLocals`) ; duplication de code 14 → 4 blocs.
- Corrigés au passage : docstring de `ask()` masquée par une instruction, un badge de notifications faussé,
  l'URL `GROQ_BASE_URL` vide qui cassait les appels.

### 3e passe (retours d'utilisation)
- **PostgreSQL en `psycopg[binary]` (v3)** : `DATABASE_URL` en `postgres(ql)://` est réécrite en
  `postgresql+psycopg://` ; `prepare_threshold=None` (pooler pgbouncer de Supabase).
- **CI** : `ENV`, `ADMIN_ROOT`, `ADMIN_TOKEN`… définis au niveau du workflow ; `DB_SSLMODE=disable` pour les conteneurs
  `postgres:16` (sans SSL, la connexion échouait : « server does not support SSL ») ; Playwright épinglé.
- **A−/A+ flottants** (n'existaient pas) : taille du texte 80–180 %, mémorisée, visible pendant tout le défilement.
- **Connexion** : message exact selon la cause (hors ligne, délai, trop de tentatives, erreur serveur, refus) au lieu de
  « vérifie l'e-mail et le jeton » ; spinner sur les boutons de connexion ; **nuage vert/rouge** de connexion Internet.
- **Admin** : navigation en barre latérale à 3 groupes (menu déroulant sur mobile) ; Notifications, Signalements et
  Journal avec recherche, filtres, pagination serveur et zone à hauteur fixe ; cartes Paramètres de hauteur fixe.

### 4e passe (en cours)
- **Bouton « Copier »** sur chaque message des assistants (élève, assistant d'épreuve et assistant de console admin) :
  copie le texte source exact (espaces, indentations, sauts de ligne) ; repli pour les contextes non sécurisés.
- **Son à la fin du chrono** : sonnerie de 3 bips générée en WebAudio (aucun fichier), vibration sur mobile,
  bouton son/muet mémorisé ; le contexte audio est préparé au clic sur Démarrer (politique d'autoplay).

### 5e passe (évolution 2026-10)
- **Éditeur d'épreuve en direct** (console admin) : sélecteur Texte / Rendu / Texte et rendu (côte à côte, empilé
  quand la colonne du formulaire est étroite) ; le champ de saisie reste monté (curseur et défilement conservés),
  le rendu est différé (`useDeferredValue`) et suit le curseur et le défilement de l'éditeur. Mode mémorisé,
  partagé entre sujet et corrigé.
- **Lecture page par page / toutes les pages** (élève ; aperçu admin en mode Rendu) : colonnes CSS, Précédent/Suivant,
  « Page n / N », flèches, PageUp/PageDown, Début/Fin, balayage tactile. Compatible A−/A+, sélection de l'assistant,
  KaTeX ; tableaux, formules et images ne sont jamais coupés ; le passage lu est conservé quand la mise en page change.
  Bascule « Pages » mémorisée (défaut : défilement continu).
- **Assistant admin : édition directe** : l'assistant voit TOUS les sujets (rang + sujet affiché) avec un plafond de
  contexte adapté (40 000 caractères au lieu de 4 000) et propose des blocs `edit sujet N` / `edit corrige N` à hunks
  SEARCH/REPLACE (correspondance exacte et unique, échec signalé par hunk). Application automatique à la fin de la
  réponse (réglage mémorisé), résumé « +3 −1 lignes » par message, bouton Annuler (refusé si le contenu a changé
  depuis), repli manuel, messages rechargés jamais réappliqués, anciens blocs `modification-*` toujours lus (sur
  clic). Tiroir non modal sur grand écran (l'éditeur reste utilisable) ; changer d'épreuve repart d'une conversation vide.
- **Assistant admin : mémoire des conversations** : plusieurs conversations par épreuve (liste déroulante, la plus
  récente rouverte à l'ouverture), « Nouvelle conversation » n'efface plus rien, suppression explicite avec
  confirmation, identifiant de conversation tiré par le client (création idempotente), historique conservé
  intégralement (plafond explicite de 200 messages au lieu d'une troncature silencieuse à 20). Une épreuve non
  enregistrée a un brouillon persisté (identifiant réservé `brouillon-<32 hex>`, purgé après 30 jours) transféré à
  l'épreuve à sa première sauvegarde (`POST /api/admin/assistant/conv/transfer`, idempotent). Anciens points d'accès
  conservés.
- **Photo de profil** : `POST` / `DELETE /api/me/avatar` (multipart). Validation du CONTENU (JPEG, PNG, WebP ; SVG,
  GIF et images animées refusés ; 2 Mo, 4 096 px, 16 Mpx mesurés sur l'en-tête avant décodage), orientation EXIF
  appliquée puis métadonnées supprimées (image reconstruite), recadrage carré 256×256, WebP. Stockage via
  `get_storage()` (S3/local), colonne `users.avatar_version` (micro-migration idempotente), service par URL signée
  (HMAC, domaine distinct des fichiers d'épreuve) avec `ETag` et cache `immutable` ; la version est strictement
  croissante (jamais de réutilisation d'URL après suppression). Photo dans l'export RGPD, purgée à la suppression du
  compte (par l'utilisateur ou l'admin). Affichée dans l'en-tête, le profil et la liste admin, avec repli sur les
  initiales. Un admin qui supprime son compte emporte aussi ses conversations avec l'assistant.
- **Traduction FR/EN (reliquat)** : balayage par arbre syntaxique (TypeScript) de tous les littéraux, textes JSX et
  attributs hors `t(...)`, puis correction : aide « Format attendu » (blocs mélangeant français et anglais),
  Import, Utilisateurs, Formules, Sauvegardes, Stats, Paramètres, profil, catalogue, lecteur (ligne de séries),
  « Tous », « Écrire », motifs de signalement du back-office, invite de bannissement, guillemets typographiques,
  niveaux du référentiel, libellés par défaut des discussions de l'assistant (reconnus dans les deux langues). Titre
  des notifications de publication traduit À LA LECTURE selon `Accept-Language` (y compris les lignes déjà stockées).
  E2E « écrans récents en anglais » (22 vérifications) et marqueurs français élargis sur les onglets admin.
  Non traduits : noms de classes et d'évaluations (noms propres du système scolaire), journaux des tâches d'import
  (serveur), contenus d'épreuves.
- **Lecture en deux colonnes** *(remplacé par la feuille A4, voir plus bas)* : dès 960 px de largeur de lecture, une page affiche deux colonnes (livre ouvert) ; en
  dessous, une seule (la bascule se fait aussi à la volée : taille du texte, redimensionnement, tiroir de l'assistant,
  le passage lu est conservé). Une cale invisible rend atteignable la dernière page quand le nombre de colonnes est impair.
- **Boutons flottants** A−/A+ et « Pages » : collés sous l'en-tête quand la page défile (sticky, `--header-h` mesuré).
- **En-tête** : navigation « bureau » dès 1024 px (burger en dessous) — fin du +3 px de défilement horizontal à 640 px.
- **Photo de profil : limites d'abus** : 10 envois par heure et par compte (les refus comptent ; `AVATAR_RATE_LIMIT=0`
  désactive en test) ; corps de requête plafonné sur `Content-Length` (2 Mo + enveloppe) AVANT toute lecture, y compris
  pour un visiteur non connecté ; le message précis du serveur est affiché (429), en français et en anglais.
- **Brouillons de l'assistant admin** : un identifiant de brouillon PAR nouvelle épreuve (au lieu d'un seul partagé : la
  première sauvegarde emportait les conversations d'épreuves sans rapport) ; les brouillons précédents restent
  consultables dans la liste (groupe « Brouillons précédents », `GET /api/admin/assistant/brouillons`) ; poursuivre une
  ancienne conversation de brouillon l'ADOPTE dans l'épreuve en cours (jamais une conversation d'une épreuve réelle).
- **Console admin : menu des onglets repliable** (grand écran) : « Replier le menu » rend la largeur de la barre
  latérale au contenu (+232 px à 1280 px, donc éditeur côte à côte plus confortable) ; replié, « Menu · section » ouvre la
  liste en volet flottant (choix d'un onglet, Échap, clic extérieur, clavier ; hauteur plafonnée pour ne pas passer sous
  le bouton flottant de l'assistant), collé sous l'en-tête au défilement, avec un bouton pour la ré-épingler. État
  mémorisé ; menu déroulant inchangé sur petit écran.
- **Sécurité** : regex d'e-mail du filtre de journalisation quadratique (ReDoS : 200 ko gelaient l'API) corrigée.
- **Accessibilité** : nom accessible contenant le texte visible (WCAG 2.5.3, règle active depuis axe-core 4.14) pour le
  logo, la cloche, l'avatar, A−/A+, le chrono, les cartes d'épreuve et les boutons des assistants ; badge de la cloche
  « 9+ » réellement affiché au-delà de 9.
- **Qualité** : lint (UP038) corrigé ; rapport axe détaillé (4 cibles par violation) ; audit axe de l'éditeur
  « Texte et rendu » et du lecteur en mode pages ; E2E : +60 vérifications (éditeur, pages, images, tactile réel CDP,
  largeurs fractionnaires, recouvrement par les boutons flottants).
- **Mise en page : grilles à 360 px** : pistes de grille `minmax(0,1fr)` explicites sous `lg` — plus de débordement horizontal
  (en-tête et console admin sans défilement horizontal de 360 à 1280 px, vérifié par E2E).
- **Console admin : mode plein écran** : bouton « Plein écran » (à côté de « Déconnexion ») ; masque l'en-tête et le pied du site, le
  titre, les statistiques, le menu des onglets et la liste des épreuves ; il ne reste qu'une barre fine « Back-office · section » avec
  « Quitter le plein écran » (aussi Échap, sans effet dans un champ de saisie ou une boîte de dialogue). Sur 1280 px, le panneau gagne
  232 px et l'éditeur davantage (liste des épreuves comprise : 638 → 1174 px mesurés). Quitter la page quitte le plein écran. Mécanisme
  commun `lib/immersif` (attribut `data-immersif` sur `<html>`, repères `data-chrome`).
- **Lecteur : feuille A4** (remplace la lecture « deux colonnes dès 960 px ») : en mode pages, la zone libre est mesurée et une feuille
  A4 portrait est centrée (hauteur = zone, largeur = hauteur/√2) ; **double page** avec filet quand la zone peut porter deux feuilles ;
  sur téléphone, toute la largeur. La largeur d'une feuille ne descend pas sous 360 px (lisibilité) : sur un écran bas, la feuille
  s'écarte alors des proportions A4. En défilement continu : feuille de 210 mm au plus, centrée, sur fond neutre, marge `clamp(1rem, 6vw, 2.4cm)`.
  Le **filigrane** est désormais dans la feuille, par-dessus le texte, et couvre toute sa hauteur (il ne couvrait que le premier écran).
  `lib/pagination` : `dimensionsFeuille`, `zoneTexte`, `RATIO_A4`, `LARGEUR_MIN_FEUILLE` à la place de `colonnesPourLargeur`.
- **Lecteur : immersion** : bouton « Immersion » (à côté de « Pages » et A−/A+, `aria-pressed`) qui masque l'en-tête, le pied de page
  et le bloc de métadonnées ; le lecteur occupe `100dvh − 3rem` (au lieu de −7 rem) ; Échap pour quitter (après avoir fermé
  l'assistant, une note ou un signalement s'ils sont ouverts) ; changer de page ou recharger quitte l'immersion (rien n'est mémorisé).
- **Qualité** : E2E 407 → **466** contrôles (feuille A4, filigrane vérifié par comparaison de pixels avec/sans, immersion, plein écran admin ;
  seuil de double page recalculé depuis la mesure du cadre) ; axe 42 → **48** états ; vitest 224 → 233 ; `a11y_axe.py` accepte `AXE_SEED=1`
  sur une base neuve.

- **Lecteur : plus aucun contenu qui dépasse à droite** : `overflow-wrap:anywhere` (liens et mots très longs, cellules de tableau qui se
  compriment), `pre` en `break-spaces`, formules affichées défilables dans tous les modes. Mesuré avant/après sur une épreuve de stress
  (tableau 6 colonnes, lien, code, formules) en bureau et mobile, pages et défilement.
- **A− plus profond** : la taille du texte descend jusqu'à 40 % (au lieu de 80 %), par pas de 10 %.
- **Pincement à deux doigts** : sur l'épreuve, il règle la taille du texte (comme A−/A+) ; le zoom de la page du site y est neutralisé
  (`touch-action` + écouteurs tactiles, gestes Safari bloqués). Hors de l'épreuve, le zoom du navigateur reste possible (accessibilité).
- **Chronomètre : sonnerie répétée** : à zéro, le motif de trois bips se répète toutes les 2,2 s jusqu'à un arrêt manuel (bouton « Arrêter
  le son » ou clic sur la pastille « Stop ») ou, au plus tard, 60 s ; il s'arrête aussi à la réinitialisation, à la fermeture, quand on
  coupe le son et quand on quitte la page.
- **Inviter des amis** : fenêtre de partage du lien du site par WhatsApp, Facebook, Telegram, SMS, e-mail, copie, ou partage natif du
  téléphone ; accessible depuis la navigation bureau, le tiroir mobile et le pied de page. Sans SDK ni script tiers.
- **Échap ferme les modales** : correction d'un défaut ancien de `useModalFocus` (fenêtre de signalement, confirmations…) ; le tiroir mobile
  se referme au clic sur n'importe quel lien.
- **À propos et Aide** : pages `/a-propos` et `/aide` (guide utilisateur) et `/aide/admin` (guide de la console, réservé aux administrateurs
  et chargé à la demande). Un test garantit que chaque onglet de la console est documenté.
- **Tuteur IA : images et texte cohérents** : le prompt coupait le contexte à 4 000 caractères mais les images (3 au plus) étaient extraites
  du texte non coupé ; elles viennent désormais du même contexte borné (`_contexte_borne`).
- **Description d'image proposée par l'IA** (console admin) : un bouton sur la vignette d'une image insérée dans le texte demande à Gemini
  (puis Groq vision) une description factuelle ; elle remplace le mot « légende » par défaut (jamais une description déjà rédigée), reste à
  relire et n'est enregistrée qu'avec « Enregistrer ». Elle devient le texte alternatif de l'image : le Tuteur IA (modèles texte seul compris)
  et les lecteurs d'écran la lisent. Route `POST /api/admin/epreuves/{id}/images/{image}/description`, 20 demandes par 10 minutes et par admin.
- **Gemini optionnel, désactivé par défaut** : il n'est appelé que si `GEMINI_ENABLED=true` ET `GEMINI_API_KEY` (en attendant la vérification de
  ses conditions d'usage pour un public de mineurs). Sans lui, le Tuteur IA et la description d'image passent par Groq ; les images sont lues par
  les modèles de vision de `GROQ_VISION_MODELS` (défaut `qwen/qwen3.8-27b`), essayés en premier **même absents de `GROQ_MODELS`** (avant, une
  image était alors ignorée en silence). Une description d'image n'utilise **que** des modèles de vision (correction d'un défaut : un repli sur un
  modèle texte seul aurait pu inventer la description).
- **Décrire une image à la main ou avec l'IA** : le bouton de la vignette ouvre une fenêtre (aperçu, zone de texte préremplie, compteur de 600
  caractères). « Proposer avec l'IA » ne fait que remplir la zone (à relire, « Rétablir mon texte ») ; « Appliquer au texte » remplace le texte
  alternatif de toutes les balises de l'image ; l'épreuve n'est enregistrée qu'avec « Enregistrer ». Si l'IA est indisponible, la saisie reste possible.
- **Étude OCR** : `docs/IDEE_NUMERISATION_EPREUVES.md` (LightOnOCR-2, OvisOCR3, Unlimited-OCR 2, MinerU : apports possibles, limites, plan de pilote)
  et banc d'essai `backend/scripts_dev/banc_ocr.py`. Aucune dépendance ni code de production ajouté.
- **Étude des fournisseurs d'IA gratuits** : `docs/ALTERNATIVES_IA_GRATUITES.md` (22 offres, limites réelles en jetons, politiques de données, proposition de cascade
  Groq → Cloudflare → OpenRouter). Constat chiffré : sur Groq gratuit, une question de texte ≈ 2 500 jetons (≈ 80 par jour et par modèle) et une question avec
  3 images (≈ 8 600 jetons) dépasse à elle seule la limite de 8 000 jetons/minute. Rien n'est branché dans l'application.
- **Outillage** : `backend/scripts_dev/run_e2e_part.sh` (lanceur d'une partie des tests bout en bout ou de l'audit axe).
- **Qualité** : E2E 466 → **598** contrôles (trois parties parallèles), axe 48 → **56** états, vitest 233 → **263**, backend 406 → **433**.
- **Cascade de fournisseurs d'IA** (03/11/2026) : Groq → Cloudflare Workers AI → OpenRouter `:free`, tous compatibles OpenAI, pilotés par la configuration
  (`CLOUDFLARE_API_KEY` + `CLOUDFLARE_ACCOUNT_ID`, `OPENROUTER_API_KEY`, `*_MODELS`, `*_VISION_MODELS`, `*_BASE_URL`) ; un fournisseur sans clé est ignoré. Utilisée par le
  Tuteur IA (réponse complète et flux), la description d'image (modèles de vision seulement) et les deux assistants d'administration. OpenRouter reçoit
  `provider.data_collection: deny` à chaque requête. Non vérifié avec de vrais comptes (identifiants de modèles par défaut, licence du modèle de vision Cloudflare,
  prise en compte du refus de collecte, minorité des utilisateurs). Backend 433 → **453** tests.
- **Frugalité en jetons** (03/11/2026) : images par question réglables (`LLM_MAX_IMAGES`, **1 par défaut** au lieu de 3 en dur) ; **cache** des réponses aux premières questions identiques
  (mémoire du processus, 24 h, 500 entrées, clé incluant les images réellement transmises donc le paywall, jamais de réponse simulée ni de flux coupé) ; **mesure** des jetons par
  fournisseur et par élève (déclarés par le fournisseur, sinon estimés à part) dans `llm_usage`, visible par `GET /api/admin/diagnostic/ia` ; **plafond de jetons par élève**
  optionnel (`LLM_DAILY_TOKENS_PER_USER`, désactivé par défaut ; message d'erreur FR/EN). Backend 453 → **484** tests.
- **Pagination : total de pages périmé après le chargement des images** (03/11/2026, correctif) : l'écouteur `load` de `PagedContent` était posé sur le flux, qui n'existe pas encore au montage
  (la feuille n'est rendue qu'après la première mesure) : il n'était donc JAMAIS installé. Quand les images arrivaient après la première pagination (réseau lent, images « lazy » des pages
  lointaines), « Page n / N » restait celui du texte seul et les dernières pages devenaient inatteignables (mesuré : 40 affichées pour 41 occupées en 1280×800, 70 pour 73 sur téléphone).
  Désormais l'écoute est posée sur le cadre, toujours monté. Test de régression dans `t_pages_images` (images retardées de 1,2 s : échoue sans le correctif) et sonde
  `probe_pagination.py` sur un long sujet (18/18 combinaisons écran × taille de texte sans défaut).
- **Atelier d'exercices** (04/11/2026) : bouton dans l'éditeur d'épreuve qui génère un BROUILLON de sujet + corrigé au format OBC (Partie A « ressources » 15 points, Partie B « compétences » 5 points). Le serveur écrit les
  titres et répartit le barème par quarts de point ; l'IA ne rédige que les questions (appels séparés : plan, un par exercice, situation, corrigé qui RÉSOUT le sujet et signale les énoncés défectueux par « ⚠ PROBLÈME »),
  avec une réparation par bloc dont le barème ne tombe pas juste. Contrôles automatiques (barème par exercice, par partie et total, exercices et corrigé complets, liens externes, questions en double, `$` non refermés) +
  contrôle strict des formules par KaTeX dans le navigateur. Modèle imposé gpt-oss-120b (`GENERATION_GROQ_MODELS`, quota séparé du Tuteur). `POST /api/admin/generation-exercices` en SSE : admin seulement, 6 demandes par 10 minutes,
  refus (409) d'une épreuve PUBLIÉE, rien d'enregistré ni de publié, journal d'audit sans le texte généré, jetons comptés. Insertion à la suite du texte existant, annulable. Aide admin FR/EN, 44 tests backend + 11 vitest + 25 contrôles E2E + 4 états axe.
  Qualité pédagogique d'un vrai modèle : non mesurée (protocole du §8 de `docs/GENERATION_EXERCICES_GRATUITE.md`).
- **Outil de mesure de l'Atelier** (04/11/2026, `backend/scripts_dev/lot_atelier.py`, hors CI) : génère un lot de 30 brouillons (10 maths, 10 physique-chimie, 10 autres matières ; thèmes d'exemple à valider) avec le vrai modèle, écrit une
  fiche de relecture CSV (Excel français), une page `lot.html` aux formules rendues et la consigne de notation de l'enseignant ; reprise après interruption sans perdre les verdicts saisis. `analyser` compare les verdicts à la référence
  publiée, applique la règle du §8 (relire coûte-t-il moins que rédiger ?) et dit si les contrôles automatiques repèrent les brouillons rejetés. 21 tests (10 mutations vérifiées) ; page de lecture vérifiée dans Chromium ; ligne de commande essayée contre le faux serveur LLM.
  Mode d'emploi : `docs/MESURE_ATELIER.md`. **Jamais joué avec un vrai modèle.**
- **Entraînement : gabarits d'exercices paramétrés** (05/11/2026, étape 3 de l'étude de génération gratuite) : page publique `/entrainement` (liste par matière et chapitre, exercice dont les valeurs changent à chaque variante, correction
  détaillée chargée à part, graine dans l'adresse pour retrouver exactement la même variante, lien à copier, signalement d'une variante fautive pour les élèves connectés) et onglet admin « Exercices types » (contrôle automatique sur 100 variantes,
  aperçu avec correction, validation, signalements à traiter). **Aucun code n'est exécuté** : un gabarit est un JSON lu par un évaluateur à liste blanche (fractions exactes, fonctions de mise en forme LaTeX, tirage déterministe par graine).
  Seuls les gabarits **validés par un enseignant pour leur contenu actuel** sont publics (validation liée au hash : modifier le fichier la retire). 11 gabarits d'exemple (9 maths, 2 physique-chimie), chacun recalculé de façon indépendante par SymPy ou
  par énumération (`scripts_dev/verif_gabarits.py`, 400 graines) ; 20 formules fausses injectées sont détectées. Données personnelles : signalements purgés à la suppression du compte et ajoutés à l'export. Le lien « Entraînement » de l'en-tête a
  fait déborder l'en-tête de 7 px à 1024 px (détecté par `t_en_tete_largeurs`) : espacement resserré à cette largeur. 304 tests backend (cœur 206, exemples 67, routes 31), 6 vitest, scénario `t_entrainement` (28 contrôles), 12 états axe.
  Guide : `docs/GABARITS.md`. **Exemples non validés par rapport au programme camerounais : livrés « À valider ».**
- **Entraînement : premier lot de gabarits en contexte camerounais** (05/11/2026) : 8 nouveaux gabarits (tontine à cotisation croissante, placement à intérêts composés, bénéfice maximal d'un commerçant, délégués de classe, moyenne
  pondérée d'un bulletin, énergie électrique d'un appareil, concentration et dilution d'une solution de sel, chute libre dans un puits), soit 19 au total, tous recalculés de façon indépendante (SymPy ou énumération, 400 graines) ; 16 formules
  fausses supplémentaires injectées sont détectées. Nouvelles fonctions de mise en forme : `texte(i, …)` (noms, villes, objets variables), `milliers` / `milliers_tex` (montants en FCFA), `decimal` (décimal exact). Les `classes` d'un gabarit sont
  désormais vérifiées contre les codes du référentiel (les 11 gabarits précédents utilisaient du texte libre : corrigés). **Chapitres inspirés d'une liste de l'Afrique francophone, programme officiel camerounais non consulté ; livrés « À valider ».**
- **Dossier de relecture des gabarits pour un enseignant** (05/11/2026) : `docs/RELECTURE_GABARITS.md` (guide sans jargon : quoi faire dans l'onglet Exercices types, colonnes de la fiche, ce que la machine a vérifié et ce qu'elle ne peut pas juger,
  couverture actuelle par matière/chapitre/classe, 7 questions sur le programme officiel, les chapitres à ajouter, les conventions de notation, les figures) et `scripts_dev/fiche_gabarits.py` (fiche CSV pour Excel français, une ligne par
  gabarit, décisions vides, tableau de couverture ; refuse des fichiers de gabarits invalides). Le chapitre « Dérivation » est renommé « Dérivabilité et étude de fonctions » (un seul libellé par notion). 8 tests (7 mutations vérifiées).

### Non réalisé (voir docs/DEPLOIEMENT_REVISION.md)
- Paiement réel (volontairement repoussé).
- Génération de sujets de 6 à 20 pages pour tester la pagination : **description seulement**, voir `docs/IDEE_GENERATION_SUJETS.md`.
- Non traduits : les contenus des épreuves (français), les noms de classes du système français (Terminale…),
  et quelques détails techniques de la console admin (identifiants, exemples de code).
